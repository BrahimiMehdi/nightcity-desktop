"""Fit a theme's wallpaper pair to the current X11 monitor geometry.

A theme names its images itself (see docs/THEMES.md):

    "wallpapers": {
      "portrait":  {"file": "~/Pictures/tall.jpg", "brightness": 0.7},
      "landscape": {"url": "https://example.org/wide.jpg", "centering": [0.5, 0.4]}
    }

`file` is a local image; `url` is downloaded once into ~/.cache/nightcity/wallpapers/src/.
Screens taller than wide get the portrait image, the others the landscape one; with only one
of the two, every screen uses it. Older installs list images in wallpapers/sources.json instead,
which still works.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import urllib.request
from PIL import Image, ImageOps, ImageEnhance

ASSETS = Path(__file__).parent / 'wallpapers'
CACHE = Path.home() / '.cache/nightcity/wallpapers'
SRC = CACHE / 'src'
AGENT = 'nightcity-desktop wallpaper fetch'


def cached(url):
    """Where fetch() keeps a downloaded wallpaper (whether or not it is there yet)."""
    ext = Path(url.split('?')[0]).suffix.lower()
    return SRC / (hashlib.sha1(url.encode()).hexdigest()[:16] + (ext if ext in ('.jpg', '.jpeg', '.png', '.webp') else '.img'))


def local_records(theme):
    """Like records(), but never downloads: only images already on disk (for thumbnails)."""
    out = {}
    for orientation, w in (theme.get('wallpapers') or {}).items():
        if not isinstance(w, dict):
            continue
        path = Path(w['file']).expanduser() if w.get('file') else (cached(w['url']) if w.get('url') else None)
        if path and path.exists():
            out[orientation] = dict(w, path=str(path))
    return out


def fetch(url):
    """Download a wallpaper once; the cached copy is used from then on."""
    SRC.mkdir(parents=True, exist_ok=True)
    target = cached(url)
    if target.exists() and target.stat().st_size:
        return target
    request = urllib.request.Request(url, headers={'User-Agent': AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as r:
            data = r.read()
    except OSError as e:
        raise RuntimeError('Could not download wallpaper %s: %s' % (url, e)) from e
    temporary = target.with_suffix('.part')
    temporary.write_bytes(data)
    temporary.replace(target)
    return target


def records(theme):
    """{orientation: record with a local 'path'} for the theme's wallpapers."""
    walls = theme.get('wallpapers')
    if isinstance(walls, dict) and walls:
        out = {}
        for orientation, w in walls.items():
            if orientation not in ('portrait', 'landscape') or not isinstance(w, dict):
                continue
            if w.get('file'):
                path = Path(w['file']).expanduser()
                if not path.exists():
                    raise ValueError('Wallpaper not found: %s' % path)
            elif w.get('url'):
                path = fetch(w['url'])
            else:
                continue
            out[orientation] = dict(w, path=str(path))
        return out
    try:
        rows = json.loads((ASSETS / 'sources.json').read_text())
    except (OSError, ValueError):
        rows = []
    return {r['orientation']: dict(r, path=r['file']) for r in rows if r.get('theme') == theme['id']}


def monitors():
    try:
        result = subprocess.run(['xrandr', '--query'],capture_output=True,text=True,check=True,timeout=5)
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError('Could not detect screens for wallpaper: ' + str(e)) from e
    layout = []
    for line in result.stdout.splitlines():
        match = re.match(r'^(\S+) connected (?:primary )?(\d+)x(\d+)([+-]\d+)([+-]\d+)',line)
        if match:
            name,w,h,x,y=match.groups()
            layout.append({'name':name,'width':int(w),'height':int(h),'x':int(x),'y':int(y)})
    if not layout:
        raise RuntimeError('No active screens found for automatic wallpapers')
    return layout


def compose(theme):
    layout = monitors()
    recs = records(theme)
    if not recs: raise ValueError('No wallpaper for '+theme['id'])
    for a, b in (('portrait', 'landscape'), ('landscape', 'portrait')):
        if a not in recs: recs[a] = recs[b]          # one image serves both orientations
    sources = {orientation:Path(row['path']) for orientation,row in recs.items()}
    signature=json.dumps([theme['id'],theme['background'],layout,recs,[(str(p),p.stat().st_mtime_ns) for p in sources.values()]],sort_keys=True)
    key=hashlib.sha256(signature.encode()).hexdigest()[:16]
    CACHE.mkdir(parents=True,exist_ok=True)
    target=CACHE/f'{theme["id"]}-{key}.png'
    if target.exists(): return target
    minx=min(m['x'] for m in layout); miny=min(m['y'] for m in layout)
    w=max(m['x']+m['width'] for m in layout)-minx
    h=max(m['y']+m['height'] for m in layout)-miny
    if w*h > 100_000_000: raise ValueError('Screen layout too large')
    canvas=Image.new('RGB',(w,h),theme['background'])
    for m in layout:
        orientation='portrait' if m['height']>m['width'] else 'landscape'
        with Image.open(sources[orientation]) as original:
            fitted=ImageOps.fit(ImageOps.exif_transpose(original).convert('RGB'),(m['width'],m['height']),method=Image.Resampling.LANCZOS,centering=tuple(recs[orientation].get('centering',[.5,.5])))
        # Portrait carries the transparent HUD: quiet the photograph behind its text.
        fitted=ImageEnhance.Brightness(fitted).enhance(float(recs[orientation].get('brightness', .48 if orientation=='portrait' else .80)))
        scrim=float(recs[orientation].get('scrim',0))
        if scrim:
            # Fade only the top toward the theme background: the transparent HUD sits there, the artwork below stays untouched.
            top,end=m['height']*.37,m['height']*.54
            ease=lambda v:v*v*(3-2*v)
            mask=Image.new('L',(1,m['height']))
            mask.putdata([int(255*scrim*ease(min(1,max(0,(end-y)/(end-top))))) for y in range(m['height'])])
            fitted=Image.composite(Image.new('RGB',fitted.size,theme['background']),fitted,mask.resize(fitted.size))
        canvas.paste(fitted,(m['x']-minx,m['y']-miny))
    temporary=target.with_suffix('.tmp.png')
    canvas.save(temporary)
    temporary.replace(target)
    return target


def has_schema(schema):
    """True when this desktop has the settings schema. (Gio.Settings.new on a missing schema
    aborts the whole process instead of raising, so ask first.)"""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    return bool(source and source.lookup(schema, True))


def set_wallpaper(path, spanned=True):
    """Show the wallpaper on Cinnamon. Elsewhere the composed image stays in the cache for you
    to set with your desktop's own tool; returns False then."""
    from gi.repository import Gio
    if not has_schema('org.cinnamon.desktop.background'):
        return False
    settings=Gio.Settings.new('org.cinnamon.desktop.background')
    settings.set_string('picture-options','spanned' if spanned else 'zoom')
    settings.set_string('picture-uri',Path(path).resolve(strict=True).as_uri())
    Gio.Settings.sync()
    return True

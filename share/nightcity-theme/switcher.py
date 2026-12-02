#!/usr/bin/python3
"""Theme picker and CLI for the installed Night City widgets."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from nightcity_theme import ROOT, VIBES, validate, vibe_of


def atomic(path, text):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)


def presets():
    return [validate(json.loads(p.read_text())) for p in sorted((ROOT / 'themes').glob('*.json'))]


def current():
    try:
        return json.loads((ROOT / 'theme.json').read_text())
    except (OSError, ValueError):
        return {}


def apply(t, vibe=None, wallpaper=True):
    """Apply a colour preset. The mode (vibe) is not the preset's to choose: it carries over
    from the active theme unless `vibe` names another."""
    t = dict(t)
    t['vibe'] = vibe or t.get('vibe') or vibe_of(current())   # a theme may pin its own mode
    validate(t)
    from wallpaper import compose, set_wallpaper
    # Prepare first: a missing image/display leaves the active widget theme intact.
    if not wallpaper:
        pass                                    # a mode switch keeps whatever is on the screens
    elif t.get('auto_wallpaper', True):
        prepared = compose(t)
        if not set_wallpaper(prepared):          # not Cinnamon: hand over the image instead
            print('Wallpaper ready: %s (set it with your desktop\'s wallpaper tool)' % prepared)
    elif t.get('wallpaper'):
        set_wallpaper(Path(t['wallpaper']).expanduser(), spanned=False)
    lua = 'return {\n' + ',\n'.join(
        '  %s = %s' % (k, json.dumps(t[k]))
        for k in ('accent', 'secondary', 'background', 'text', 'muted', 'warning', 'corners', 'radius', 'opacity'))
    # Conky cannot import the Python vibe table: hand it the typefaces and wording it swaps in.
    vibe = VIBES[vibe_of(t)]
    lua += ',\n  vibe = %s,\n  fonts = {%s},\n  labels = {%s}\n}\n' % (
        json.dumps(vibe_of(t)),
        ', '.join('[%s] = {%s, %s}' % (json.dumps(k), json.dumps(v[0]), v[2]) for k, v in vibe['fonts'].items()),
        ', '.join('[%s] = %s' % (json.dumps(k, ensure_ascii=False), json.dumps(v, ensure_ascii=False))
                  for k, v in vibe['labels'].items()))
    atomic(ROOT / 'theme.lua', lua)
    atomic(ROOT / 'theme.json', json.dumps(t, indent=2) + '\n')
    # Top bar, Alt-Tab, menus and window frames; a failure here must not undo the widget theme.
    desktop_error = None
    try:
        from desktop_theme import activate
        activate(t)
    except Exception as e:
        desktop_error = 'Widget theme saved; desktop theme could not be applied: ' + str(e)
    # Conky's signal reload can race its execpi worker; restart only those panels.
    units = ('nightcity-conky@hud.service', 'nightcity-conky@calendar.service')
    # Intentional user switches should not exhaust systemd's start-rate limit.
    subprocess.run(['systemctl', '--user', 'reset-failed', *units],
                   capture_output=True, text=True, timeout=5)
    result = subprocess.run(['systemctl', '--user', 'try-restart', *units],
                            capture_output=True, text=True, timeout=10)
    if result.returncode:
        raise RuntimeError('Widget theme saved; Conky could not reload: ' + result.stderr.strip())
    if desktop_error:
        raise RuntimeError(desktop_error)


def gui():
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import Gtk, Gdk
    import cairo
    window = Gtk.Window(title='Widget themes')
    window.set_default_size(520, 560)
    window.set_border_width(24)
    window.connect('destroy', Gtk.main_quit)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    window.add(box)
    title = Gtk.Label(xalign=0)
    title.set_markup('<span size="xx-large" weight="bold">Widget themes</span>')
    box.pack_start(title, False, False, 0)
    desc = Gtk.Label(label='The same widgets, a different atmosphere.\nRadio playback keeps going when you switch.', xalign=0)
    box.pack_start(desc, False, False, 0)
    choices = Gtk.ComboBoxText()
    items = {t['id']: t for t in presets()}
    for key in ('cyberpunk', 'nord', 'ember', 'matrix'):
        if key in items: choices.append(key, items[key]['name'])
    for key in items:
        if key not in ('cyberpunk', 'nord', 'ember', 'matrix'): choices.append(key, items[key]['name'])
    current = json.loads((ROOT / 'theme.json').read_text())
    choices.set_active_id(current['id'])
    box.pack_start(choices, False, False, 0)
    note = Gtk.Label(xalign=0, wrap=True)
    box.pack_start(note, False, False, 0)
    preview = Gtk.DrawingArea()
    preview.set_size_request(460, 170)
    box.pack_start(preview, True, True, 0)
    from nightcity_theme import Theme, rgb
    class Sample:
        path = Theme.path
        t = current
    sample = Sample()
    def draw(_area, cr):
        t = sample.t
        w = preview.get_allocated_width()
        sample.path(cr, 1, 1, w-2, 164, 16)
        cr.set_source_rgb(*rgb(t['background'])); cr.fill_preserve()
        cr.set_source_rgb(*rgb(t['secondary'])); cr.set_line_width(1); cr.stroke()
        for label, x, y, size, color in [('RADIO PORT',24,38,22,'accent'),
                ('NIGHTRIDE FM',24,79,18,'text'),('SYNTHWAVE · ON AIR',24,104,13,'secondary')]:
            cr.select_font_face('Rajdhani', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(size); cr.set_source_rgb(*rgb(t[color])); cr.move_to(x,y); cr.show_text(label)
        for i in range(24):
            cr.set_source_rgb(*rgb(t['accent'] if i < 16 else t['muted']))
            cr.rectangle(24+i*(w-48)/24,130,(w-48)/24-4,8); cr.fill()
        return False
    preview.connect('draw',draw)
    opacity = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, .3, 1, .05)
    opacity.set_digits(2)
    opacity.set_value(current['opacity'])
    box.pack_start(Gtk.Label(label='Widget background opacity', xalign=0),False,False,0)
    box.pack_start(opacity,False,False,0)
    wallpaper = Gtk.CheckButton(label='Apply matching wallpapers to every screen')
    wallpaper.set_active(current.get('auto_wallpaper', True))
    box.pack_start(wallpaper,False,False,0)
    box.pack_start(Gtk.Label(label='Curated images are cached locally and fitted automatically.', xalign=0, wrap=True),False,False,0)
    status = Gtk.Label(xalign=0,wrap=True)
    box.pack_end(status,False,False,0)
    button = Gtk.Button(label='Apply theme')
    box.pack_end(button,False,False,0)
    def selected(_control=None):
        sample.t = dict(items[choices.get_active_id()])
        opacity.set_value(sample.t['opacity'])
        note.set_text(sample.t['description'])
        preview.queue_draw()
    def opacity_changed(_control):
        sample.t['opacity'] = opacity.get_value()
    def clicked(_button):
        try:
            sample.t['auto_wallpaper'] = wallpaper.get_active()
            apply(sample.t)
            status.set_text(sample.t['name'] + ' applied.')
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as e:
            status.set_text(str(e))
    choices.connect('changed', selected)
    opacity.connect('value-changed', opacity_changed)
    button.connect('clicked', clicked)
    selected()
    opacity.set_value(current['opacity'])
    window.show_all()
    Gtk.main()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('theme', nargs='?', help='Preset ID; omit to open the picker')
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--mode', help='Switch the desktop mode and keep the colours: %s, or "next"' % ', '.join(VIBES))
    parser.add_argument('--opacity', type=float, help='Widget background opacity, 0.3 to 1 (default: the preset value)')
    parser.add_argument('--wallpaper', choices=('on', 'off'), help='Apply the matching wallpapers (default: the preset setting)')
    args = parser.parse_args()
    try:
        if args.mode and args.mode != 'next' and args.mode not in VIBES:
            parser.error('Unknown mode. Choose from: ' + ', '.join(VIBES))
        if args.list:
            for t in presets(): print(t['id'] + ' — ' + t['name'])
        elif args.mode and not args.theme:
            t, ids = current(), list(VIBES)
            if not t: parser.error('No active theme yet; apply a preset first.')
            mode = ids[(ids.index(vibe_of(t)) + 1) % len(ids)] if args.mode == 'next' else args.mode
            apply(t, vibe=mode, wallpaper=False); print(VIBES[mode]['name'].title() + ' mode')
        elif args.theme:
            matches = [t for t in presets() if t['id'] == args.theme]
            if not matches: parser.error('Unknown theme. Use --list.')
            t = dict(matches[0])
            if args.opacity is not None: t['opacity'] = round(min(1, max(.3, args.opacity)), 2)
            if args.wallpaper: t['auto_wallpaper'] = args.wallpaper == 'on'
            apply(t, vibe=None if args.mode in (None, 'next') else args.mode); print(t['name'] + ' applied')
        else: gui()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        print(str(e), file=sys.stderr); sys.exit(1)

if __name__ == '__main__': main()

"""Per-preset Cinnamon shell + GTK themes, so the top bar, Alt-Tab, menus and
window frames follow the widgets.

Each preset gets ~/.themes/NightCity-<id>, recoloured from the two hand-made
Cyberpunk sources (the NightCity shell theme and its Tokyonight GTK base).
Cyberpunk itself keeps using those originals untouched.
"""
import colorsys
import hashlib
import json
from pathlib import Path
import re
import shutil

from nightcity_theme import rgb

THEMES = Path.home() / '.themes'
SHELL_SRC = THEMES / 'NightCity'
GTK_SRC = THEMES / 'Tokyonight-Red-Dark-Storm'
MENU_ICON = Path.home() / '.local/share/icons/nightcity/nightcity-menu.svg'
MENU_APPLET = Path.home() / '.config/cinnamon/spices/Cinnamenu@json'
VERSION = '6'

BASE_L = colorsys.rgb_to_hls(*rgb('#24283b'))[1]   # the source window background
PRIMARY = {'#f7768e': 'accent', '#f52a65': 'accent', '#ff2a4d': 'accent', '#2de2e6': 'secondary'}
HEX6 = re.compile(r'(?<![\w(#"])#([0-9a-fA-F]{6})(?![0-9a-fA-F])|(?<=[:"\s,(])#([0-9a-fA-F]{6})(?![0-9a-fA-F])')
HEX3 = re.compile(r'(?<=[:\s,(])#([0-9a-fA-F]{3})(?![0-9a-fA-F\w-])')
FUNC = re.compile(r'rgb(a?)\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*([,)])')
BLOCK = re.compile(r'\{[^{}]*\}')
DEFINE = re.compile(r'^@define-color[^;]*;', re.M)
RADIUS = re.compile(r'((?:border(?:-[a-z]+)*-radius|-gtk-outline-radius)\s*:)([^;}]*)')
PX = re.compile(r'(\d+(?:\.\d+)?)px')
COMMENT = re.compile(r'/\*.*?\*/', re.S)


def _hex(c):
    return '#%02x%02x%02x' % tuple(round(min(1, max(0, v)) * 255) for v in c)


class Palette:
    """Maps every colour of the Cyberpunk sources onto a preset's roles."""

    def __init__(self, t):
        self.role = {k: rgb(t[k]) for k in ('accent', 'secondary', 'text', 'muted')}
        if sum(rgb(t['background'])) / 3 > .5:
            # Light preset: the shell/GTK sources only recolour into a dark theme, so keep their
            # dark surfaces and use the preset's paper background as the ink instead of its dark text.
            self.role['text'] = rgb(t['background'])
        h, l, s = colorsys.rgb_to_hls(*rgb(t['background']))
        self.hue, self.sat = h, min(s, .35)
        # Windows sit a touch lighter than the widget ink, as they do in Cyberpunk.
        self.window_l = min(max(l + .05, .11), .20)
        self.cache = {}

    def _lit(self, role, delta=0.0, scale=1.0):
        h, l, s = colorsys.rgb_to_hls(*self.role[role])
        return colorsys.hls_to_rgb(h, min(.97, max(.04, l * scale + delta)), s)

    def map(self, c):
        key = tuple(round(v * 255) for v in c)
        if key not in self.cache:
            self.cache[key] = self._map(tuple(v / 255 for v in key), _hex(c))
        return self.cache[key]

    def _map(self, c, name):
        if name in ('#000000', '#ffffff'):
            return c                                  # shadows and icon glyphs stay neutral
        if name in PRIMARY:
            return self.role[PRIMARY[name]]
        h, l, s = colorsys.rgb_to_hls(*c)
        deg = h * 360
        if s < .12 or (200 <= deg <= 262 and s < .42):
            if l < .42:                               # surfaces: retint on the preset's ink ramp
                return colorsys.hls_to_rgb(self.hue, min(.5, max(.025, self.window_l + l - BASE_L)), self.sat)
            if l < .72:
                return self._lit('muted', scale=l / .48)
            return self._lit('text', scale=l / .92)
        if s >= .45 and (deg >= 330 or deg <= 12):
            return self._lit('accent', delta=(l - .65) * .6)
        if s >= .5 and 168 <= deg <= 196:
            return self._lit('secondary', delta=(l - .54) * .6)
        return c                                      # warnings, links, success keep their meaning

    # ---- text
    def colours(self, text):
        def hex6(m):
            return _hex(self.map(rgb('#' + (m.group(1) or m.group(2)))))

        def hex3(m):
            return _hex(self.map(rgb('#' + ''.join(ch * 2 for ch in m.group(1)))))

        def func(m):
            r, g, b = (round(v * 255) for v in self.map(tuple(int(m.group(i)) / 255 for i in (2, 3, 4))))
            return 'rgb%s(%d, %d, %d%s' % (m.group(1), r, g, b, m.group(5))
        return FUNC.sub(func, HEX3.sub(hex3, HEX6.sub(hex6, text)))

    def css(self, text, radius):
        """Recolour declarations only (never selectors like #add-color-button) and rescale corners."""
        def px(m):
            v = float(m.group(1))
            return m.group(0) if v >= 100 else '%dpx' % round(v * radius / 12)

        def body(m):
            return RADIUS.sub(lambda r: r.group(1) + PX.sub(px, r.group(2)), self.colours(m.group(0)))
        # Commented-out SASS carries stray braces; park comments so blocks are found reliably.
        comments = []

        def park(m):
            comments.append(m.group(0))
            return '/*%d*/' % (len(comments) - 1)
        text = DEFINE.sub(lambda m: self.colours(m.group(0)), BLOCK.sub(body, COMMENT.sub(park, text)))
        return re.sub(r'/\*(\d+)\*/', lambda m: comments[int(m.group(1))], text)

    def png(self, src, dst):
        import numpy as np
        from PIL import Image
        with Image.open(src) as im:
            a = np.array(im.convert('RGBA'))
        flat = a.reshape(-1, 4)
        uniq, inverse = np.unique(flat[:, :3], axis=0, return_inverse=True)
        mapped = np.array([[round(v * 255) for v in self.map(tuple(u / 255))] for u in uniq], dtype=np.uint8)
        flat[:, :3] = mapped[inverse.reshape(-1)]
        Image.fromarray(flat.reshape(a.shape), 'RGBA').save(dst)


def rounded(t, r):
    """The Cyberpunk shell overrides are deliberately sharp; soften them for round presets."""
    a = '%d, %d, %d' % tuple(round(v * 255) for v in rgb(t['accent']))
    s = '%d, %d, %d' % tuple(round(v * 255) for v in rgb(t['secondary']))
    small = max(4, round(r * .6))
    return f'''
/* ---------- rounded preset: {t['id']} ---------- */
.menu .popup-menu-content, .popup-menu .popup-menu-content, .popup-combo-menu .popup-menu-content {{
  border-radius: {r}px; border: 1px solid rgba({a}, 0.5);
}}
.menu .popup-menu-item, .popup-menu .popup-menu-item, .popup-combo-menu .popup-menu-item {{ border-radius: {small}px; border-left: 0px solid transparent; }}
.menu .popup-menu-item:hover, .menu .popup-menu-item:active,
.popup-menu .popup-menu-item:hover, .popup-menu .popup-menu-item:active,
.popup-combo-menu .popup-menu-item:hover, .popup-combo-menu .popup-menu-item:active {{ border-radius: {small}px; border-left: 0px solid transparent; }}
.menu .popup-sub-menu, .popup-menu .popup-sub-menu {{ border-radius: {small}px; border-left: 0px solid transparent; }}
.panel-top .applet-box:hover, .panel-top .applet-box:checked {{ border-radius: {small}px; border-bottom: 0px solid transparent; }}
.panel-top .panel-button:hover, .panel-top .panel-status-button:hover {{ border-radius: {small}px; }}
.workspace-button {{ border-radius: 5px; }}
#menu-search-entry {{ border-radius: {r}px; }}
.menu-category-button, .menu-category-button-greyed, .menu-category-button-selected, .menu-category-button-hover {{ border-radius: {small}px; border-left: 0px solid transparent; }}
.menu-application-button, .menu-application-button-selected {{ border-radius: {small}px; }}
.menu-favorites-box {{ border-radius: {r}px; }}
.menu-favorites-button, .menu-favorites-button:hover {{ border-radius: {small}px; border-left: 0px solid transparent; }}
.menu-places-button {{ border-radius: {small}px; }}
.calendar-day-base, .calendar-today, .calendar-today:active, .calendar-today:focus, .calendar-today:hover {{ border-radius: {small}px; }}
.calendar-events-main-box {{ border-radius: {r}px; }}
.switcher-list {{ border-radius: {r + 6}px; border: 1px solid rgba({a}, 0.55); }}
.switcher-list .item-box, .switcher-list .item-box:outlined {{ border-radius: {r}px; }}
.switcher-list .item-box:selected {{ border-radius: {r}px; border: 2px solid rgb({a}); }}
.grouped-window-list-thumbnail-menu {{ border-radius: {r}px; }}
.grouped-window-list-thumbnail-menu .item-box {{ border-radius: {small}px; }}
.osd-window, .workspace-switch-osd, .media-keys-osd {{ border-radius: {r + 4}px; }}
.level, .level-bar {{ border-radius: 9999px; }}
#notification {{ border-radius: {r}px; border: 1px solid rgba({s}, 0.4); }}
.nc-notification-icon, #notification.nc-notification .notification-button {{ border-radius: {small}px; }}
.nc-tray-group {{ border-radius: {r}px; border: 1px solid rgba({s}, 0.3); }}
.nc-tray-button, .nc-tray-icon-button, .nc-tray-group-count {{ border-radius: {small}px; }}
'''


def names(t):
    if t['id'] == 'cyberpunk':
        return {'shell': SHELL_SRC.name, 'gtk': GTK_SRC.name, 'icon': str(MENU_ICON)}
    name = 'NightCity-' + t['id']
    return {'shell': name, 'gtk': name, 'icon': str(MENU_ICON.with_name('nightcity-menu-%s.svg' % t['id']))}


def _tree(pal, src, dst, radius, extra=''):
    for path in sorted(src.rglob('*')):
        out = dst / path.relative_to(src)
        if path.is_dir():
            out.mkdir(parents=True, exist_ok=True)
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        suffix = path.suffix.lower()
        if suffix == '.css':
            out.write_text(pal.css(path.read_text(), radius) + (extra if path.name == 'cinnamon.css' else ''))
        elif suffix in ('.svg', '.rc') or path.name == 'gtkrc':
            out.write_text(pal.colours(path.read_text()))
        elif suffix == '.png' and path.name != 'thumbnail.png':
            pal.png(path, out)
        else:
            shutil.copy2(path, out)


def build(t):
    """Generate (or reuse) the preset's desktop theme; returns its shell, GTK and menu-icon names."""
    out = names(t)
    if t['id'] == 'cyberpunk':
        return out
    dst = THEMES / out['shell']
    keys = ('accent', 'secondary', 'background', 'text', 'muted', 'corners', 'radius')
    sources = [SHELL_SRC / 'cinnamon/cinnamon.css', GTK_SRC / 'gtk-3.0/gtk.css', MENU_ICON]
    stamp = hashlib.sha256(json.dumps([VERSION, [t[k] for k in keys],
                                       [p.stat().st_mtime_ns for p in sources]]).encode()).hexdigest()
    marker = dst / '.nightcity-stamp'
    if marker.exists() and marker.read_text() == stamp and Path(out['icon']).exists():
        return out
    pal = Palette(t)
    radius = 0 if t['corners'] == 'square' else min(max(round(t['radius']), 6), 16)
    staging = THEMES / ('.' + dst.name + '.tmp')
    shutil.rmtree(staging, ignore_errors=True)
    _tree(pal, SHELL_SRC / 'cinnamon', staging / 'cinnamon', radius,
          rounded(t, radius) if t['corners'] == 'round' else '')
    for part in ('gtk-2.0', 'gtk-3.0', 'gtk-4.0'):
        _tree(pal, GTK_SRC / part, staging / part, radius)
    (staging / 'index.theme').write_text(
        '[Desktop Entry]\nType=X-GNOME-Metatheme\nName=%s\n'
        'Comment=Generated by the Night City theme switcher for the %s preset\nEncoding=UTF-8\n\n'
        '[X-GNOME-Metatheme]\nGtkTheme=%s\nMetacityTheme=%s\n' % (dst.name, t['name'], dst.name, dst.name))
    (staging / '.nightcity-stamp').write_text(stamp)
    old = THEMES / ('.' + dst.name + '.old')
    shutil.rmtree(old, ignore_errors=True)
    if dst.exists():
        dst.rename(old)
    staging.rename(dst)
    shutil.rmtree(old, ignore_errors=True)
    Path(out['icon']).write_text(pal.colours(MENU_ICON.read_text()))
    out['rebuilt'] = True
    return out


def activate(t):
    """Point Cinnamon, GTK and the panel menu icon at the preset's theme."""
    from gi.repository import Gio, GLib
    from wallpaper import has_schema
    if not all(has_schema(s) for s in ('org.cinnamon.theme', 'org.cinnamon.desktop.interface',
                                       'org.cinnamon.desktop.wm.preferences')):
        return                                   # not Cinnamon: the widgets are themed, the desktop is left alone
    out = build(t)
    shell = Gio.Settings.new('org.cinnamon.theme')
    reread = out.get('rebuilt') and shell.get_string('name') == out['shell']
    shell.set_string('name', out['shell'])
    Gio.Settings.new('org.cinnamon.desktop.interface').set_string('gtk-theme', out['gtk'])
    Gio.Settings.new('org.cinnamon.desktop.wm.preferences').set_string('theme', out['gtk'])
    Gio.Settings.sync()

    def cinnamon(method, args=None):
        # Best effort: the settings above already took effect if Cinnamon is not answering.
        try:
            proxy = Gio.DBusProxy.new_for_bus_sync(Gio.BusType.SESSION, Gio.DBusProxyFlags.NONE, None,
                                                   'org.Cinnamon', '/org/Cinnamon', 'org.Cinnamon', None)
            proxy.call_sync(method, args, Gio.DBusCallFlags.NONE, 3000, None)
        except GLib.Error:
            pass
    if reread:
        cinnamon('ReloadTheme')                       # same name, new files
    for config in MENU_APPLET.glob('*.json'):
        try:
            data = json.loads(config.read_text())
            entry = data.get('menu-icon')
            if not isinstance(entry, dict) or '/icons/nightcity/nightcity-menu' not in str(entry.get('value')):
                continue                              # the user picked a different icon: leave it alone
            if entry['value'] != out['icon']:
                entry['value'] = out['icon']
                config.write_text(json.dumps(data, indent=4, ensure_ascii=False))
            # The applet only repaints when told, the same way Cinnamon's own settings window does it.
            cinnamon('updateSetting', GLib.Variant('(ssss)', (MENU_APPLET.name, config.stem, 'menu-icon',
                                                              json.dumps(out['icon']))))
        except (OSError, ValueError):
            continue
    return out

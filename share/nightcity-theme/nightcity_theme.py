"""Shared live theme tokens for the existing Night City Cairo widgets."""
import json
import math
import os
from pathlib import Path
import time

ROOT = Path.home() / '.config/nightcity'
ROLES = {'RED': 'accent', 'TEAL': 'secondary', 'INK': 'background', 'TXT': 'text',
         'LIGHT': 'text', 'DIM': 'muted', 'AMB': 'warning',
         'ACTIVE_FILL': 'active_fill', 'HOVER_FILL': 'hover_fill'}

# A vibe is the desktop's mode: everything besides the colours. Typefaces, wording, the
# corner ornament, the radio dial and what the terminal panel shows. It is chosen on its
# own (MODE in the theme picker, or `switcher.py --mode <id>`) and stays put while colour
# presets come and go; the switcher records it in theme.json as "vibe".
#   videos: folder whose clips the terminal panel loops, ahead of the vibe's shaders
#   clips:  how those clips are drawn while FX is on: 'ascii' (typed out in the theme's
#           colours on the terminal grid) or 'shader' (through shaders/<vibe>/film.glsl)
#   fonts:  widget font -> (replacement, size factor, HUD size factor)   labels: exact string -> wording
#           (the HUD factor matches the old line height, so Conky's fixed layout does not drift)
#   canvas: 'ascii' (anims/*.py) or 'shader' (shaders/<vibe>/*.frag)
VIBES = {
    'nightcity': {'name': 'NIGHT CITY', 'canvas': 'ascii', 'fonts': {}, 'labels': {}},
    'clair-obscur': {
        'name': 'CLAIR OBSCUR',
        'canvas': 'shader',
        'videos': '~/Videos/Clair Obscur',
        'fonts': {'Rajdhani': ('Cinzel', .84, .947), 'Orbitron': ('Playfair Display', .9, .941)},
        'labels': {
            'RADIO PORT': 'CONSERVATOIRE',
            'NIGHT CITY BROADCAST': 'ONDES DE LUMIÈRE',
            'OFFLINE  ·  LOCAL LIBRARY': 'HORS LIGNE  ·  PHONOGRAPH',
            'SELECT A STATION TO TUNE IN': 'CHOOSE A PROGRAMME',
            'NO STATIONS IN THIS MODE': 'NO PROGRAMME IN THIS MODE',
            'TUNING IN…': 'THE ORCHESTRA TUNES…',
            'NO SIGNAL': 'SILENCE',
            'NIGHT CITY OS': 'EXPEDITION 33  ·  LUMIÈRE',
            'TERMINAL': 'ATELIER',
        },
    },
}


# A theme change glides instead of snapping: each widget's colours ease to the new palette over
# GLIDE seconds, starting SWEEP['delay'] seconds late. The Shell sets that delay from the widget's
# height on the monitor, so the new palette washes down the desktop from the top widget to the
# bottom one, and draws the sweeping line itself (Theme.sweep holds this process's timing).
GLIDE = .6
SWEEP = {'delay': 0.0}


def ease(f):
    f = min(1.0, max(0.0, f))
    return 1 - (1 - f) ** 3


def vibe_of(t):
    return (t or {}).get('vibe') or 'nightcity'


def validate(t):
    if not isinstance(t, dict):
        raise ValueError('Theme must be an object')
    for key in ('id', 'name', 'description'):
        if not isinstance(t.get(key), str) or not t[key].strip():
            raise ValueError('Missing theme ' + key)
    for role in ROLES.values():
        value = t[role]
        if not isinstance(value, str) or len(value) != 7 or value[0] != '#':
            raise ValueError('Invalid color: ' + role)
        int(value[1:], 16)
    if t['corners'] not in ('cut', 'round', 'square'):
        raise ValueError('Corners must be cut, round, or square')
    if not isinstance(t['opacity'], (int, float)) or not isinstance(t['radius'], (int, float)):
        raise ValueError('Opacity and radius must be numbers')
    if not 0 <= t['opacity'] <= 1 or not 0 <= t['radius'] <= 48:
        raise ValueError('Invalid opacity or radius')
    if vibe_of(t) not in VIBES:
        raise ValueError('Unknown vibe: ' + str(t.get('vibe')))
    return t


def rgb(value):
    return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5))


class Theme:
    sweep = None                    # (start, end) of the current glide in this process

    def __init__(self, namespace):
        self.ns = namespace
        self.original = {k: namespace[k] for k in ROLES if k in namespace}
        self.t = None
        self.stamp = None
        self.glide = None
        self.refresh()
        from gi.repository import GLib
        GLib.timeout_add(500, self.poll)

    def refresh(self):
        path = Path(os.environ.get('NIGHTCITY_THEME_FILE', str(ROOT / 'theme.json')))
        try:
            stamp = (str(path), path.stat().st_mtime_ns)
            if stamp == self.stamp:
                return False
            t = validate(json.loads(path.read_text()))
        except (OSError, ValueError, KeyError, TypeError):
            return False  # Keep the last valid theme while a file is being edited.
        first = self.t is None
        self.t, self.stamp = t, stamp
        target = {key: original if t['id'] == 'cyberpunk' else rgb(t[ROLES[key]])
                  for key, original in self.original.items()}
        if first or os.environ.get('NIGHTCITY_NO_GLIDE'):
            self.ns.update(target)
            return True
        start = time.time() + SWEEP['delay']
        self.glide = (start, {k: self.ns[k] for k in target}, target)
        Theme.sweep = (start, start + GLIDE)
        from gi.repository import GLib
        GLib.timeout_add(33, self.step)
        return True

    def step(self):
        """One frame of the glide; the colours every widget reads move a little closer."""
        if not self.glide:
            return False
        start, old, new = self.glide
        f = ease((time.time() - start) / GLIDE)
        for k in new:
            self.ns[k] = tuple(a + (b - a) * f for a, b in zip(old[k], new[k]))
        from gi.repository import Gtk
        for window in Gtk.Window.list_toplevels():
            window.queue_draw()
        if f >= 1:
            self.glide = None
            return False
        return True

    def poll(self):
        if self.refresh():
            from gi.repository import Gtk
            for window in Gtk.Window.list_toplevels():
                window.queue_draw()
        return True

    def color(self, role):
        return rgb(self.t[role]) if self.t else self.ns.get('INK', (0.05, 0.06, 0.1))

    def alpha(self, fallback):
        return self.t['opacity'] if self.t and (self.t['id'] != 'cyberpunk' or self.t['opacity'] != 0.8) else fallback

    # ---- vibe: typefaces, wording and ornament that follow the preset
    @property
    def vibe(self):
        return vibe_of(self.t)

    def face(self, font, size):
        """The typeface (and size) the active vibe uses in place of a widget font."""
        name, factor = VIBES[self.vibe]['fonts'].get(font, (font, 1))[:2]
        return name, size * factor

    def label(self, s):
        return VIBES[self.vibe]['labels'].get(s, s)

    def corner(self, cr, w, h, cut=16):
        """Leave the panel's corner accent as the current path; the caller strokes it.
        It traces the panel's own top-left corner, exactly as `path` draws it for the preset
        (cut, round or square, same cut and radius), so the two always line up."""
        cr.new_path()
        if self.vibe == 'clair-obscur':
            # A gilt picture frame: a bracket in every corner and a lozenge on the first.
            for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
                ox, oy = (5.5 if sx > 0 else w - 5.5), (5.5 if sy > 0 else h - 5.5)
                cr.move_to(ox, oy + sy * 26)
                cr.line_to(ox, oy)
                cr.line_to(ox + sx * 26, oy)
            cr.set_line_width(1)
            cr.stroke()
            cr.move_to(5.5, 1.5); cr.line_to(9.5, 5.5); cr.line_to(5.5, 9.5); cr.line_to(1.5, 5.5)
            cr.close_path()
            cr.fill()
            return
        t = self.t or {'corners': 'cut', 'radius': 16}
        o = 1.0                                      # the 2 px accent sits on the panel's .5 px edge
        if t['corners'] == 'round':
            r = min(t['radius'], (w - 1) / 2, (h - 1) / 2)
            c = .5 + r                               # the panel arc's centre (see path)
            cr.move_to(o, max(40, r + 24))
            cr.line_to(o, c)
            cr.arc(c, c, max(0.0, r - .5), math.pi, 1.5 * math.pi)
            cr.line_to(max(70, r + 54), o)
        elif t['corners'] == 'square':
            cr.move_to(o, 40)
            cr.line_to(o, o)
            cr.line_to(70, o)
        else:
            c = min(cut, (w - 1) / 2, (h - 1) / 2)
            cr.move_to(o, 40)
            cr.line_to(o, .5 + c - (o - .5))         # on the panel's diagonal x + y = c + 1
            cr.line_to(.5 + c - (o - .5), o)
            cr.line_to(70, o)

    def path(self, cr, x, y, w, h, cut):
        t = self.t or {'corners': 'cut', 'radius': 16}
        cr.new_path()
        if t['corners'] == 'square':
            cr.rectangle(x, y, w, h)
        elif t['corners'] == 'round':
            r = min(t['radius'], w / 2, h / 2)
            for cx, cy, start in ((x+w-r, y+r, -math.pi/2),
                                  (x+w-r, y+h-r, 0), (x+r, y+h-r, math.pi/2),
                                  (x+r, y+r, math.pi)):
                cr.arc(cx, cy, r, start, start+math.pi/2)
            cr.close_path()
        else:
            c = min(cut, w / 2, h / 2)
            cr.move_to(x+c, y)
            for px, py in ((x+w, y), (x+w, y+h-c), (x+w-c, y+h), (x, y+h), (x, y+c)):
                cr.line_to(px, py)
            cr.close_path()

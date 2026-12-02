"""The Night City widget kit: one button, one meter, one label, one status mark, one spacing scale.

Every widget draws its controls with these, so the five widgets read as one desktop. All of
it is plain cairo in widget pixels and paints only with the live theme roles, so presets and
modes apply on their own.

    from nightcity_kit import kit
    k = kit(globals())                  # roles from the widget's live RED/TEAL/INK/TXT/DIM/AMB
    k.button(cr, x, y, w, h, 'SYNC', state='hover', icon='sync')
    k.meter(cr, x, y, w, .5, pace=.4)   # value and, optionally, where an even pace would be
    k.label(cr, 'WEEK', x, y)           # small mono caps
    k.head(cr, 'AI LINK', x, y)         # the widget title, with its accent bar
    k.rule(cr, x, y, w)
    k.pip(cr, x, y, 'SUCCESS')

Spacing: multiples of SPACE (4 px). Type: titles in Rajdhani bold (the vibe maps it), numbers
in Orbitron, everything small and tabular in JetBrains Mono.

Also here, shared by the Shell: `Audio` (the cava level the HUD equaliser reads) and
`idle_ms()` (time since the last keyboard or pointer input).
"""
import ctypes
import ctypes.util
import math
import time

import cairo

SPACE = 4
MONO = 'JetBrainsMono Nerd Font'
TITLE = 'Rajdhani'
NUMBER = 'Orbitron'
CAVA = '/tmp/conky-cava.txt'


def mix(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b))


class Kit:
    def __init__(self, ns):
        from nightcity_theme import Theme
        self.ns = ns
        theme = ns.get('_THEME')
        self.theme = theme if isinstance(theme, Theme) else None

    # live roles, read on every use so a theme change (or its glide) shows at once; a widget that
    # does not keep a role among its globals gets it from the live theme
    def _role(self, name, role, fallback):
        if name in self.ns:
            return self.ns[name]
        if self.theme and self.theme.t:
            from nightcity_theme import rgb
            return rgb(self.theme.t[role])
        return fallback

    accent = property(lambda s: s._role('RED', 'accent', (1, .165, .302)))
    secondary = property(lambda s: s._role('TEAL', 'secondary', (.176, .886, .902)))
    ink = property(lambda s: s._role('INK', 'background', (.051, .059, .102)))
    text_col = property(lambda s: s._role('TXT', 'text', (.902, .914, .949)))
    muted = property(lambda s: s._role('DIM', 'muted', (.42, .44, .54)))
    warn = property(lambda s: s._role('AMB', 'warning', (1, .72, .3)))

    # ---- primitives
    def path(self, cr, x, y, w, h, c=5):
        if self.theme:
            return self.theme.path(cr, x, y, w, h, c)
        cr.new_path()
        cr.rectangle(x, y, w, h)

    def face(self, font, size):
        return self.theme.face(font, size) if self.theme else (font, size)

    def text(self, cr, s, x, y, size, col, bold=False, align='left', font=MONO, alpha=1.0, maxw=None):
        font, size = self.face(font, size)
        cr.select_font_face(font, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(size)
        if maxw:
            while len(s) > 2 and cr.text_extents(s).x_advance > maxw:
                s = s[:-2] + '…'
        adv = cr.text_extents(s).x_advance
        if align == 'right':
            x -= adv
        elif align == 'center':
            x -= adv / 2
        cr.set_source_rgba(*col, alpha)
        cr.move_to(x, y)
        cr.show_text(s)
        cr.new_path()
        return adv

    # ---- components
    def head(self, cr, title, x=24, y=25, size=15, sub=None):
        """The widget title: a 3 px accent bar and the name; an optional mono sub-label after it."""
        cr.set_source_rgba(*self.accent, 1)
        cr.rectangle(x, y - 14, 3, 16)
        cr.fill()
        adv = self.text(cr, title, x + 10, y, size, self.accent, bold=True, font=TITLE)
        if sub:
            self.text(cr, '// ' + sub, x + 10 + adv + 10, y - 1, 9, self.muted)
        return x + 10 + adv

    def label(self, cr, s, x, y, col=None, size=8, align='left', bold=False, alpha=1.0):
        return self.text(cr, s, x, y, size, col or self.muted, bold=bold, align=align, alpha=alpha)

    def rule(self, cr, x, y, w, alpha=.22):
        cr.set_source_rgba(*self.secondary, alpha)
        cr.rectangle(x, y, w, 1)
        cr.fill()

    def button(self, cr, x, y, w, h, label=None, state='idle', icon=None, size=11, role=None):
        """state: idle, hover, on, disabled. One look everywhere: a theme-cornered plate,
        a 1 px outline, filled when on. Icons are drawn, never glyphs."""
        col = role or self.accent
        fill = {'on': .85, 'hover': .28, 'idle': .08, 'disabled': .03}.get(state, .08)
        self.path(cr, x + .5, y + .5, w - 1, h - 1, min(5, h / 4))
        cr.set_source_rgba(*col, fill)
        cr.fill_preserve()
        cr.set_source_rgba(*col, .35 if state == 'disabled' else .85)
        cr.set_line_width(1)
        cr.stroke()
        ink = self.ink if state == 'on' else (self.text_col if state == 'hover' else col)
        alpha = .4 if state == 'disabled' else 1
        if icon and label:
            iw = h * .5
            lw = self._measure(cr, label, size)
            x0 = x + (w - iw - 6 - lw) / 2
            self.icon(cr, icon, x0 + iw / 2, y + h / 2, iw, ink, alpha)
            self.text(cr, label, x0 + iw + 6, y + h / 2 + size * .36, size, ink, bold=True, font=TITLE, alpha=alpha)
        elif icon:
            self.icon(cr, icon, x + w / 2, y + h / 2, min(w, h) * .5, ink, alpha)
        elif label:
            self.text(cr, label, x + w / 2, y + h / 2 + size * .36, size, ink, bold=True, font=TITLE,
                      align='center', alpha=alpha)

    def _measure(self, cr, s, size):
        font, size = self.face(TITLE, size)
        cr.select_font_face(font, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(size)
        return cr.text_extents(s).x_advance

    def icon(self, cr, name, cx, cy, s, col, alpha=1.0):
        """Vector icons in one 1.6 px stroke language: prev next play pause power sync up down."""
        cr.save()
        cr.new_path()
        cr.set_source_rgba(*col, alpha)
        cr.set_line_width(1.6)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        h = s / 2
        if name in ('play', 'next', 'prev'):
            d = -1 if name == 'prev' else 1
            off = -h * .25 if name != 'play' else 0
            cr.move_to(cx - d * h * .55 + off * d, cy - h * .8)
            cr.line_to(cx + d * h * .75 + off * d, cy)
            cr.line_to(cx - d * h * .55 + off * d, cy + h * .8)
            cr.close_path()
            cr.fill()
            if name != 'play':
                cr.rectangle(cx + d * h * .72 - (0 if d > 0 else 1.8), cy - h * .8, 1.8, h * 1.6)
                cr.fill()
        elif name == 'pause':
            for dx in (-h * .45, h * .2):
                cr.rectangle(cx + dx, cy - h * .8, h * .3, h * 1.6)
            cr.fill()
        elif name == 'power':
            cr.arc(cx, cy, h * .8, -math.pi / 2 + .7, 3 * math.pi / 2 - .7)
            cr.stroke()
            cr.move_to(cx, cy - h)
            cr.line_to(cx, cy - h * .1)
            cr.stroke()
        elif name == 'sync':
            for a0 in (0, math.pi):
                cr.new_path()
                cr.arc(cx, cy, h * .8, a0 + .35, a0 + math.pi - .35)
                cr.stroke()
                ex, ey = cx + h * .8 * math.cos(a0 + math.pi - .35), cy + h * .8 * math.sin(a0 + math.pi - .35)
                sgn = 1 if a0 == 0 else -1
                cr.move_to(ex - sgn * h * .35, ey - sgn * h * .05)
                cr.line_to(ex, ey)
                cr.line_to(ex + sgn * h * .1, ey - sgn * h * .38)
                cr.stroke()
        elif name in ('up', 'down'):
            d = -1 if name == 'up' else 1
            cr.move_to(cx - h * .7, cy - d * h * .35)
            cr.line_to(cx, cy + d * h * .4)
            cr.line_to(cx + h * .7, cy - d * h * .35)
            cr.stroke()
        cr.restore()

    def meter(self, cr, x, y, w, value, pace=None, h=6, role=None, grow=1.0):
        """A thin bar. value 0..1. With pace (0..1, where an even burn would be by now) a tick
        marks it, and the part of the bar beyond the tick turns warm: you are ahead of pace."""
        value = max(0.0, min(1.0, value))
        role = role or self.secondary
        cr.set_source_rgba(*self.muted, .18)
        cr.rectangle(x, y, w, h)
        cr.fill()
        v = w * value * grow
        if pace is None or value <= pace:
            cr.set_source_rgba(*role, .95)
            cr.rectangle(x, y, v, h)
            cr.fill()
        else:
            p = w * max(0.0, min(1.0, pace))
            cr.set_source_rgba(*role, .95)
            cr.rectangle(x, y, min(v, p), h)
            cr.fill()
            if v > p:
                cr.set_source_rgba(*(self.accent if value > .85 else self.warn), .95)
                cr.rectangle(x + p, y, v - p, h)
                cr.fill()
        if pace is not None:
            px = x + w * max(0.0, min(1.0, pace))
            cr.set_source_rgba(*self.text_col, .85)
            cr.rectangle(px - .5, y - 3, 1.5, h + 6)
            cr.fill()

    def arc(self, cr, cx, cy, r, value, role=None, width=2.0):
        """A countdown or progress ring: the track, then value (0..1) of it from twelve o'clock."""
        cr.new_path()
        cr.set_line_width(width)
        cr.set_source_rgba(*self.muted, .22)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        if value > 0:
            cr.set_source_rgba(*(role or self.secondary), .95)
            cr.arc(cx, cy, r, -math.pi / 2, -math.pi / 2 + 2 * math.pi * min(1.0, value))
            cr.stroke()

    def pip(self, cr, x, y, state, now=None, r=4.5):
        """Status as drawn marks: SUCCESS ring+tick, FAILURE filled+cross, PENDING turning arc,
        LIVE a filled pulse, anything else a quiet dot."""
        cr.new_path()
        cr.set_line_width(1.4)
        now = time.time() if now is None else now
        if state == 'SUCCESS':
            cr.set_source_rgba(*self.secondary, 1)
            cr.arc(x, y, r, 0, 2 * math.pi)
            cr.stroke()
            cr.move_to(x - 2.2, y + .2); cr.line_to(x - .6, y + 1.8); cr.line_to(x + 2.4, y - 1.6)
            cr.stroke()
        elif state in ('FAILURE', 'ERROR'):
            cr.set_source_rgba(*self.accent, 1)
            cr.arc(x, y, r, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(*self.ink, 1)
            cr.move_to(x - 1.8, y - 1.8); cr.line_to(x + 1.8, y + 1.8)
            cr.move_to(x + 1.8, y - 1.8); cr.line_to(x - 1.8, y + 1.8)
            cr.stroke()
        elif state in ('PENDING', 'EXPECTED'):
            a = now * 5
            cr.set_source_rgba(*self.warn, .3)
            cr.arc(x, y, r, 0, 2 * math.pi)
            cr.stroke()
            cr.new_path()
            cr.set_source_rgba(*self.warn, 1)
            cr.arc(x, y, r, a, a + 1.8)
            cr.stroke()
        elif state == 'LIVE':
            p = .5 + .5 * math.sin(now * 3)
            cr.set_source_rgba(*self.accent, .25 * p)
            cr.arc(x, y, r + 2, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgba(*self.accent, 1)
            cr.arc(x, y, r * .6, 0, 2 * math.pi)
            cr.fill()
        else:
            cr.set_source_rgba(*self.muted, .45)
            cr.arc(x, y, 1.6, 0, 2 * math.pi)
            cr.fill()
        cr.new_path()


def kit(ns):
    return Kit(ns)


# ---- shared by the Shell: the music and the person
class Audio:
    """Smoothed cava frame (the one the HUD equaliser reads): level and bass, 0..1, silent if missing."""

    def __init__(self):
        self.level = self.bass = 0.0
        self.read_at = 0.0

    def read(self):
        now = time.monotonic()
        if now - self.read_at < .05:
            return self.level
        self.read_at = now
        try:
            with open(CAVA) as f:
                vals = [int(v) / 100 for v in f.read().strip().split(';') if v]
        except (OSError, ValueError):
            vals = []
        lv = sum(vals) / len(vals) if vals else 0.0
        bs = sum(vals[:max(1, len(vals) // 5)]) / max(1, len(vals) // 5) if vals else 0.0
        self.level += (lv - self.level) * (.6 if lv > self.level else .18)   # fast attack, slow release
        self.bass += (bs - self.bass) * (.7 if bs > self.bass else .2)
        return self.level


class _Idle:
    """Milliseconds since the last input, from the X screensaver extension; None if unavailable."""

    def __init__(self):
        self.ok = False
        try:
            class Info(ctypes.Structure):
                _fields_ = [('window', ctypes.c_ulong), ('state', ctypes.c_int), ('kind', ctypes.c_int),
                            ('til_or_since', ctypes.c_ulong), ('idle', ctypes.c_ulong),
                            ('eventMask', ctypes.c_ulong)]
            self.xss = ctypes.CDLL(ctypes.util.find_library('Xss'))
            x11 = ctypes.CDLL(ctypes.util.find_library('X11'))
            x11.XOpenDisplay.restype = ctypes.c_void_p
            x11.XDefaultRootWindow.restype = ctypes.c_ulong
            x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
            self.dpy = x11.XOpenDisplay(None)
            if not self.dpy:
                return
            self.root = x11.XDefaultRootWindow(self.dpy)
            self.xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(Info)
            self.xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(Info)]
            self.info = self.xss.XScreenSaverAllocInfo()
            self.ok = True
        except (OSError, AttributeError, TypeError):
            self.ok = False

    def __call__(self):
        if not self.ok:
            return None
        try:
            self.xss.XScreenSaverQueryInfo(self.dpy, self.root, self.info)
            return self.info.contents.idle
        except Exception:
            return None


_idle = None


def idle_ms():
    global _idle
    if _idle is None:
        _idle = _Idle()
    return _idle()

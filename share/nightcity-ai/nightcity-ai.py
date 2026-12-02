#!/usr/bin/env python3
"""Night City "AI LINK" panel — Claude + Codex usage on the portrait screen.

A transparent, always-below desktop card drawn with cairo (same look as the conky
HUD). Shows Claude's weekly and Fable weekly limits, Codex's 5-hour and weekly limits,
and Claude's usage credits. Data comes from ~/.config/conky/cyberpunk/scripts/ai-usage.py,
which this panel runs on start, every 30 minutes, and when SYNC is clicked.

Flags:  --render out.png   draw one frame to a PNG and exit (for previews)
"""
import math
import os
import subprocess
import sys
import time

import cairo
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

HOME = os.path.expanduser('~')
CACHE = os.path.join(HOME, '.cache', 'nightcity', 'ai-usage.txt')
FETCH = os.path.join(HOME, '.config', 'conky', 'cyberpunk', 'scripts', 'ai-usage.py')
LOCK = '/tmp/nightcity-ai-usage.lock'
EVERY = 30 * 60

# native size; the layout (nightcity_layout.py) decides where on which monitor it sits
X, Y, W, H = 552, 1296, 464, 316

RED = (1.00, 0.165, 0.302)
TEAL = (0.176, 0.886, 0.902)
INK = (0.051, 0.059, 0.102)
TXT = (0.902, 0.914, 0.949)
DIM = (0.42, 0.44, 0.54)
AMB = (1.00, 0.72, 0.30)
FONT = 'Rajdhani'
MONO = 'JetBrainsMono Nerd Font'


def read_cache():
    d = {}
    try:
        for line in open(CACHE):
            if '=' in line:
                k, v = line.rstrip('\n').split('=', 1)
                d[k] = v
    except OSError:
        pass
    return d


def num(d, k):
    try:
        return float(d[k])
    except (KeyError, ValueError):
        return None


def level_color(p):
    return RED if p >= 80 else AMB if p >= 50 else TEAL


def fmt_reset(epoch):
    if epoch is None:
        return ''
    s = int(epoch - time.time())
    if s <= 0:
        return 'RESET'
    if s < 86400:
        return f'{s // 3600}H {s % 3600 // 60:02d}M'
    return time.strftime('%a %H:%M', time.localtime(epoch)).upper()


def fmt_ago(epoch):
    if epoch is None:
        return 'NEVER'
    s = int(time.time() - epoch)
    if s < 60:
        return 'JUST NOW'
    if s < 3600:
        return f'{s // 60}M AGO'
    return f'{s // 3600}H AGO'


def plan_label(p):
    if not p:
        return ''
    for pre in ('default_', 'claude_'):
        if p.startswith(pre):
            p = p[len(pre):]
    return p.replace('_', ' ').upper()


class Painter:
    def __init__(self, cr):
        self.cr = cr

    def rgba(self, c, a=1.0):
        self.cr.set_source_rgba(c[0], c[1], c[2], a)

    def text(self, s, x, y, size, col, bold=False, align='left', font=FONT, alpha=1.0):
        cr = self.cr
        font, size = _THEME.face(font, size)
        cr.select_font_face(font, cairo.FONT_SLANT_NORMAL,
                            cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(size)
        adv = cr.text_extents(s).x_advance
        if align == 'right':
            x -= adv
        elif align == 'center':
            x -= adv / 2
        self.rgba(col, alpha)
        cr.move_to(x, y)
        cr.show_text(s)
        return adv

    def chamfer(self, x, y, w, h, c):
        return _THEME.path(self.cr, x, y, w, h, c)


# layout: one 4 px rhythm, one left edge, one right edge
L = 24                      # left text edge
ROW = 24                    # row height
COL_BAR = 72                # meter start
COL_NUM = 364               # right edge of the % number
RING_R = 7

# window lengths per limit, for the pace marker and the countdown ring
WINDOWS = {'5h': 5 * 3600, 'week': 7 * 86400, 'fable': 7 * 86400}


def window_left(epoch, length, now):
    """Fraction of the limit's window still to run (0..1), or None without a reset time."""
    if epoch is None or not length:
        return None
    return max(0.0, min(1.0, (epoch - now) / length))


def draw_panel(cr, w, h, d, syncing, hover):
    p = Painter(cr)
    k = K
    now = time.time()
    R = w - L                                   # right edge
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_rgba(0, 0, 0, 0)
    cr.paint()
    cr.set_operator(cairo.OPERATOR_OVER)

    # glass card, cut corner, neon edges
    p.chamfer(0.5, 0.5, w - 1, h - 1, 16)
    p.rgba(INK, _THEME.alpha(0.80))
    cr.fill_preserve()
    p.rgba(TEAL, 0.22)
    cr.set_line_width(1)
    cr.stroke()
    p.rgba(RED, 0.9)
    cr.set_line_width(2)
    _THEME.corner(cr, w, h)
    cr.stroke()

    # header: title + last sync, SYNC button on the right edge
    bx, by, bw, bh = button_rect(w)
    k.head(cr, _THEME.label('AI LINK'), L, 32, sub=f'SYNC {fmt_ago(num(d, "updated"))}')
    if syncing:
        k.button(cr, bx, by, bw, bh, 'SYNCING', state='on', icon='sync')
    else:
        k.button(cr, bx, by, bw, bh, 'SYNC', state='hover' if hover else 'idle', icon='sync')
    k.rule(cr, L, 52, w - 2 * L)

    def pct_text(s, cy, col):
        k.text(cr, s, COL_NUM, cy + 4, 10, col, bold=True, align='right', font='Orbitron')

    def row(prefix, key, label, top):
        cy = top + ROW / 2
        k.label(cr, label, L, cy + 3)
        v = num(d, f'{prefix}_{key}')
        reset = num(d, f'{prefix}_{key}_reset')
        left = window_left(reset, WINDOWS.get(key), now)
        pace = None if left is None else 1 - left
        bw_ = COL_NUM - 48 - COL_BAR
        if v is None:
            k.meter(cr, COL_BAR, cy - 2, bw_, 0, h=4)
            pct_text('--', cy, DIM)
        else:
            f = v / 100
            k.meter(cr, COL_BAR, cy - 2, bw_, f, pace=pace, h=4)
            col = RED if v > 85 else AMB if pace is not None and f > pace else TXT
            pct_text(f'{int(round(v))}%', cy, col)
        if left is not None:
            k.arc(cr, COL_NUM + 12 + RING_R, cy, RING_R, left, width=1.6)
            k.label(cr, fmt_reset(reset), COL_NUM + 12 + 2 * RING_R + 6, cy + 3)

    def section(prefix, title, base, rows):
        tw = k.text(cr, _THEME.label(title), L, base, 15, TXT, bold=True, font=FONT)
        x = L + tw + 12
        plan = plan_label(d.get(f'{prefix}_plan'))
        if plan:
            pw = k.label(cr, plan, x + 8, base - 1, col=TEAL, bold=True) + 16
            k.path(cr, x + .5, base - 12.5, pw, 16, 4)
            p.rgba(TEAL, 0.10)
            cr.fill_preserve()
            p.rgba(TEAL, 0.45)
            cr.set_line_width(1)
            cr.stroke()
            x += pw + 12
        err = d.get(f'{prefix}_err')
        if err:
            k.text(cr, '! ' + err.upper(), R, base - 1, 8, RED, bold=True, align='right',
                   maxw=R - x)
        for i, (key, label) in enumerate(rows):
            row(prefix, key, label, base + 8 + ROW * i)
        return base + 8 + ROW * len(rows)

    # Claude: the 5-hour window is gone; weekly (all models) and the Fable weekly cap remain.
    rows = [('week', 'WEEK'), ('fable', 'FABLE')]
    if num(d, 'claude_5h') is not None:
        rows.insert(0, ('5h', '5 HRS'))
    top = section('claude', 'CLAUDE', 80, rows[:2])

    # usage credits ("extra usage" past the plan limits)
    cy = top + ROW / 2
    k.label(cr, 'EXTRA', L, cy + 3)
    used, lim = num(d, 'claude_extra_used'), num(d, 'claude_extra_limit')
    bw_ = COL_NUM - 48 - COL_BAR
    if d.get('claude_extra_on') == '1' and lim:
        pct = (used or 0) / lim * 100
        k.meter(cr, COL_BAR, cy - 2, bw_, pct / 100, h=4)
        pct_text(f'{int(round(pct))}%', cy, RED if pct > 85 else TXT)
        k.label(cr, f'${used or 0:.0f} / ${lim:.0f}', COL_NUM + 12, cy + 3)
    else:
        k.meter(cr, COL_BAR, cy - 2, bw_, 0, h=4)
        pct_text('OFF' if d.get('claude_extra_on') == '0' else '--', cy, DIM)

    section('codex', 'CODEX', top + ROW + 28, (('5h', '5 HRS'), ('week', 'WEEK')))

    # footer: legend on the left, next automatic sync on the right
    fy = h - 32
    k.rule(cr, L, fy - 20, w - 2 * L, alpha=.14)
    p.rgba(TXT, 0.85)
    cr.rectangle(L, fy - 8, 1.5, 10)
    cr.fill()
    x = L + 8 + k.label(cr, 'EVEN PACE', L + 8, fy)
    k.arc(cr, x + 16 + 4, fy - 3, 4, .66, width=1.4)
    k.label(cr, 'WINDOW LEFT', x + 16 + 16, fy)
    upd = num(d, 'updated')
    mins = int(max(0, (upd or 0) + EVERY - now) // 60) if upd else 0
    nx = R - k.label(cr, f'{mins:02d} MIN', R, fy, col=TEAL, bold=True, align='right')
    k.label(cr, 'NEXT SYNC ', nx, fy, align='right')


def button_rect(w):
    bw, bh = 104, 28
    return (w - L - bw, 12, bw, bh)


class Panel(Gtk.Window):
    def __init__(self):
        super().__init__(title='nightcity-ai')
        self.set_wmclass('nightcity-ai', 'NightcityAI')
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.set_app_paintable(True)
        self.set_decorated(False)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_below(True)
        self.set_accept_focus(False)
        self.stick()
        from nightcity_layout import Shell
        self.shell = Shell(self, 'ai')         # placement, scale, minimize, right-click menu
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK
                        | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect('draw', self.on_draw)
        self.connect('button-press-event', self.on_click)
        self.connect('motion-notify-event', self.on_motion)
        self.connect('leave-notify-event', self.on_leave)
        self.connect('destroy', Gtk.main_quit)
        self.hover = False
        self.proc = None
        self.data = read_cache()
        GLib.timeout_add_seconds(1, self.tick)
        if time.time() - (num(self.data, 'updated') or 0) >= EVERY:   # skip if the cache is fresh
            self.fetch()

    def fetch(self):
        if self.proc and self.proc.poll() is None:
            return
        self.proc = subprocess.Popen([FETCH], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.queue_draw()

    def syncing(self):
        return (self.proc is not None and self.proc.poll() is None) or os.path.exists(LOCK)

    def tick(self):
        self.data = read_cache()
        updated = num(self.data, 'updated') or 0
        if time.time() - updated >= EVERY and not self.syncing():
            self.fetch()
        # redraw only when something visible changed: the data, the sync state, or the minute
        sig = (tuple(sorted(self.data.items())), self.syncing(), int(time.time() // 60))
        if sig != getattr(self, '_sig', None):
            self._sig = sig
            self.queue_draw()
        return True

    def on_draw(self, _w, cr):
        draw_panel(cr, W, H, self.data, self.syncing(), self.hover)
        return False

    def in_button(self, x, y):
        bx, by, bw, bh = button_rect(W)
        return bx <= x <= bx + bw and by <= y <= by + bh

    def on_click(self, _w, ev):
        if ev.button == 1 and self.in_button(ev.x, ev.y):
            self.fetch()
        return True

    def on_motion(self, _w, ev):
        h = self.in_button(ev.x, ev.y)
        if h != self.hover:
            self.hover = h
            win = self.get_window()
            if win:
                win.set_cursor(Gdk.Cursor.new_from_name(win.get_display(), 'pointer') if h else None)
            self.queue_draw()

    def on_leave(self, *_):
        if self.hover:
            self.hover = False
            self.queue_draw()



def _gray(cr):
    """PNG renders: greyscale text smoothing (sub-pixel smoothing smears coloured text on a transparent PNG)."""
    fo = cairo.FontOptions()
    fo.set_antialias(cairo.ANTIALIAS_GRAY)
    cr.set_font_options(fo)
    return cr

def main():
    if len(sys.argv) > 2 and sys.argv[1] == '--render':
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        draw_panel(_gray(cairo.Context(surf)), W, H, read_cache(), False, False)
        surf.write_to_png(sys.argv[2])
        return
    Panel().show_all()
    Gtk.main()



# Shared styling; widgets retain their behavior and reload tokens live.
sys.path.insert(0, os.path.expanduser('~/.local/share/nightcity-theme'))
from nightcity_theme import Theme
_THEME = Theme(globals())
from nightcity_kit import kit  # noqa: E402  (needs the theme dir on sys.path)
K = kit(globals())

if __name__ == '__main__':
    main()

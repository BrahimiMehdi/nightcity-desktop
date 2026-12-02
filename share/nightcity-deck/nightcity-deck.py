#!/usr/bin/env python3
"""Night City music deck — now playing + transport controls + neon spectrum.

Bottom card of the portrait screen (replaces the old conky deck so it can take clicks).
Talks to whatever MPRIS player is active (Night City Radio, Brave/YouTube, Spotify, ...)
through playerctl:  click PREV / PLAY-PAUSE / NEXT, or click the progress bar to seek.
For the live radio, pause = stop and next/prev = change station.
The spectrum reads the cava feed the nightcity-cava service writes to /tmp/conky-cava.txt.

Tracks without art get a generated cover (seeded by title + artist); the progress strip records
the track's loudness as it plays.

Flags:  --render out.png   draw one frame of a made-up track to a PNG and exit; with it:
          --title T --artist A   --art IMAGE (real cover, tints the spectrum)   --live (no length)
          --idle (nothing playing)   --hover prev|play|next   --bench (time 50 frames)
"""
import hashlib
import math
import os
import subprocess
import sys
import threading
import time
import urllib.request

import cairo
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

HOME = os.path.expanduser('~')
ART_CACHE = os.path.join(HOME, '.cache', 'nightcity', 'art')
CAVA = '/tmp/conky-cava.txt'
MAX_ART = 4 * 1024 * 1024            # album-art download cap (bytes)

X, Y, W, H = 64, 1636, 952, 220

RED = (1.00, 0.165, 0.302)
TEAL = (0.176, 0.886, 0.902)
INK = (0.051, 0.059, 0.102)
TXT = (0.902, 0.914, 0.949)
DIM = (0.42, 0.44, 0.54)
FONT = 'Rajdhani'
MONO = 'JetBrainsMono Nerd Font'

# Layout on a 4 px grid: left edge 24, right edge W - 24.
L, R = 24, W - 24
HEAD_Y = 28                             # header baseline
ART = (L, 44, 124)                      # x, y, size  (44..168)
TX = ART[0] + ART[2] + 16               # text column (164)
VIS = (500, 44, R, 168)                 # spectrum x0, top, x1, base
DIV_X = VIS[0] - 16                     # divider between text column and spectrum
TEXT_W = DIV_X - 16 - TX                # title / artist width before ellipsis
BTNS = {'prev': (TX, 132, 40, 36), 'play': (TX + 48, 132, 56, 36), 'next': (TX + 112, 132, 40, 36)}
SLOTS = 200                             # loudness trace resolution
BAR = (L + 52, 180, SLOTS * 4, 24)      # trace / seek strip: x 76..876, y 180..204
TRACE_CY = BAR[1] + BAR[3] // 2


def rgba(cr, c, a=1.0):
    cr.set_source_rgba(c[0], c[1], c[2], a)


def mix(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b))


def chamfer(cr, x, y, w, h, c):
    return _THEME.path(cr, x, y, w, h, c)


def fmt_t(s):
    s = int(max(0, s))
    return '%d:%02d' % (s // 60, s % 60) if s < 3600 else '%d:%02d:%02d' % (s // 3600, s % 3600 // 60, s % 60)


def read_bars():
    try:
        with open(CAVA) as f:
            line = f.readline()
        return [int(v) for v in line.split(';') if v.strip().isdigit()]
    except OSError:
        return []


def roles():
    return (RED, TEAL, INK, TXT, DIM, _THEME.vibe)


_FIT = {}


def fit(cr, s, size, font, bold, maxw):
    """s shortened with an ellipsis to fit maxw in that face (memoised: titles repeat every frame)."""
    face, fsize = _THEME.face(font, size)
    key = (s, face, fsize, bold, maxw)
    out = _FIT.get(key)
    if out is None:
        cr.select_font_face(face, cairo.FONT_SLANT_NORMAL,
                            cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(fsize)
        out = s
        if cr.text_extents(s).x_advance > maxw:
            lo, hi = 0, len(s)
            while lo < hi:                              # longest prefix that fits with the ellipsis
                mid = (lo + hi + 1) // 2
                if cr.text_extents(s[:mid].rstrip() + '…').x_advance <= maxw:
                    lo = mid
                else:
                    hi = mid - 1
            out = s[:lo].rstrip() + '…'
        if len(_FIT) > 64:
            _FIT.clear()
        _FIT[key] = out
    return out


# ---------------------------------------------------------------- generated cover
def initials(artist, title):
    words = [w for w in (artist or title or '').replace('&', ' ').split() if w[:1].isalnum()]
    return ''.join(w[0] for w in words[:2]).upper()


def make_cover(title, artist, size):
    """A stable cover for a track without art: one of four patterns, seeded by title + artist,
    painted only with the live theme roles."""
    import random
    seed = int(hashlib.sha1(('%s\0%s' % (title, artist)).encode()).hexdigest()[:12], 16)
    rnd = random.Random(seed)
    S = size
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, S, S)
    cr = cairo.Context(surf)
    A, B, T, M, I = RED, TEAL, TXT, DIM, INK
    if rnd.random() < .35:                          # some covers lead with the secondary
        A, B = B, A
    rgba(cr, mix(I, A, .10))
    cr.paint()
    kind = seed % 4
    if kind == 0:                                   # sun over a horizon, perspective grid below
        hz = S * rnd.uniform(.56, .68)
        sky = cairo.LinearGradient(0, 0, 0, hz)
        sky.add_color_stop_rgb(0, *mix(I, B, .12))
        sky.add_color_stop_rgb(1, *mix(I, A, .38))
        cr.set_source(sky)
        cr.rectangle(0, 0, S, hz)
        cr.fill()
        sx, r = S * rnd.uniform(.32, .68), S * rnd.uniform(.2, .3)
        cr.save()
        cr.arc(sx, hz, r, math.pi, 2 * math.pi)
        cr.clip()
        sun = cairo.LinearGradient(0, hz - r, 0, hz)
        sun.add_color_stop_rgb(0, *mix(A, T, .55))
        sun.add_color_stop_rgb(1, *A)
        cr.set_source(sun)
        cr.paint()
        rgba(cr, mix(I, A, .38))                    # slices cut through the lower half
        y, gap = hz - r * .45, 1.5
        while y < hz:
            cr.rectangle(0, y, S, gap)
            y += gap + 4
            gap += 1.2
        cr.fill()
        cr.restore()
        rgba(cr, mix(I, B, .06))
        cr.rectangle(0, hz, S, S - hz)
        cr.fill()
        rgba(cr, B, .55)
        cr.set_line_width(1)
        y, step = hz + 2, 3.0
        while y < S:
            cr.move_to(0, int(y) + .5); cr.line_to(S, int(y) + .5)
            y += step
            step *= 1.45
        for i in range(-8, 9):
            cr.move_to(sx + i * 4, hz)
            cr.line_to(sx + i * S * .22, S)
        cr.stroke()
        rgba(cr, A, .9)
        cr.rectangle(0, hz - .5, S, 1.2)
        cr.fill()
    elif kind == 1:                                 # concentric arcs from a corner
        cx, cy = rnd.choice(((0, 0), (S, 0), (0, S), (S, S), (S / 2, S)))
        cols = [A, B, M, mix(A, T, .4)]
        rnd.shuffle(cols)
        rad, j = S * 1.5, 0
        while rad > 4:
            w = rnd.choice((6, 8, 10, 14, 18))
            rgba(cr, cols[j % len(cols)], rnd.choice((.95, .75, .5)))
            cr.arc(cx, cy, rad, 0, 2 * math.pi)
            cr.fill()
            rad -= w
            j += 1
            if rnd.random() < .45:              # a band of panel ink between some rings
                rgba(cr, mix(I, A, .10))
                cr.arc(cx, cy, rad, 0, 2 * math.pi)
                cr.fill()
                rad -= rnd.choice((2, 4, 6))
    elif kind == 2:                                 # truchet tiles: quarter arcs on a grid
        n = rnd.choice((4, 5, 6))
        c = S / n
        cells = [(gx * c, gy * c, rnd.random() < .22, rnd.choice((B, M)), rnd.random() < .5, (gx + gy) % 3)
                 for gy in range(n) for gx in range(n)]
        for x, y, tint, col, _flip, _alt in cells:    # tints first, so no tile ever covers a neighbour's arc
            if tint:
                rgba(cr, col, .22)
                cr.rectangle(x, y, c, c)
                cr.fill()
        cr.set_line_width(c * .2)
        for x, y, _tint, _col, flip, alt in cells:
            rgba(cr, A if alt else B, .9)
            cr.new_path()
            if flip:
                cr.arc(x, y, c / 2, 0, math.pi / 2); cr.new_sub_path()
                cr.arc(x + c, y + c, c / 2, math.pi, 1.5 * math.pi)
            else:
                cr.arc(x + c, y, c / 2, math.pi / 2, math.pi); cr.new_sub_path()
                cr.arc(x, y + c, c / 2, 1.5 * math.pi, 2 * math.pi)
            cr.stroke()
    else:                                           # bands at an angle, one bright disc
        cr.save()
        cr.translate(S / 2, S / 2)
        cr.rotate(rnd.choice((0, .785, -.785, 1.571, .4)))
        y = -S
        cols = [A, B, M, mix(A, B, .5), I]
        while y < S:
            w = rnd.choice((4, 6, 10, 14, 20))
            rgba(cr, rnd.choice(cols), rnd.choice((.9, .6, .35)))
            cr.rectangle(-S, y, 2 * S, w)
            cr.fill()
            y += w + rnd.choice((0, 2, 4))
        cr.restore()
        rgba(cr, mix(I, A, .1))
        dx, dy, dr = S * rnd.uniform(.3, .7), S * rnd.uniform(.3, .55), S * rnd.uniform(.14, .22)
        cr.arc(dx, dy, dr + 4, 0, 2 * math.pi)
        cr.fill()
        rgba(cr, mix(A, T, .3))
        cr.arc(dx, dy, dr, 0, 2 * math.pi)
        cr.fill()
    ini = initials(artist, title)
    if ini:                                         # artist initials over a soft foot shade
        shade = cairo.LinearGradient(0, S - 44, 0, S)
        shade.add_color_stop_rgba(0, *I, 0)
        shade.add_color_stop_rgba(1, *I, .8)
        cr.set_source(shade)
        cr.rectangle(0, S - 44, S, 44)
        cr.fill()
        k.text(cr, ini, 8, S - 10, 20, T, bold=True, font=FONT, alpha=.95)
    surf.flush()
    return surf


def dominant(pb):
    """A saturated version of the cover's average colour, weighted toward its colourful pixels."""
    import colorsys
    try:
        sm = pb.scale_simple(12, 12, GdkPixbuf.InterpType.BILINEAR)
        px, n, rs = sm.get_pixels(), sm.get_n_channels(), sm.get_rowstride()
    except Exception:
        return None
    tr = tg = tb = tw = 0.0
    for y in range(12):
        for x in range(12):
            o = y * rs + x * n
            r, g, b = px[o] / 255, px[o + 1] / 255, px[o + 2] / 255
            w = .08 + max(r, g, b) - min(r, g, b)
            tr, tg, tb, tw = tr + r * w, tg + g * w, tb + b * w, tw + w
    h, s, v = colorsys.rgb_to_hsv(tr / tw, tg / tw, tb / tw)
    return colorsys.hsv_to_rgb(h, min(1, s * 1.6 + .2), max(v, .78))


class Fx:
    """Per-track state that outlives a frame: peak caps, the loudness trace, cached surfaces."""

    def __init__(self):
        self.peaks, self.vel, self.hold = [], [], []
        self.t = None
        self.key, self.sums, self.cnt = None, [0.0] * SLOTS, [0] * SLOTS
        self.covers = {}
        self.tint_for, self.tint = None, None
        self.spec = (None, None)

    # peak caps: hold the max, then fall under gravity
    def feed_peaks(self, bars, now):
        n = len(bars)
        if len(self.peaks) != n:
            self.peaks, self.vel, self.hold = list(map(float, bars)), [0.0] * n, [now] * n
        dt = min(.25, now - self.t) if self.t else 0
        self.t = now
        for i, v in enumerate(bars):
            if v >= self.peaks[i]:
                self.peaks[i], self.vel[i], self.hold[i] = float(v), 0.0, now + .35
            elif now > self.hold[i]:
                self.vel[i] += 220 * dt
                self.peaks[i] = max(float(v), self.peaks[i] - self.vel[i] * dt)

    def falling(self, bars):
        return any(p > b + .5 for p, b in zip(self.peaks, bars))

    # loudness trace, per track, indexed by position
    def track(self, st):
        key = (st.get('title'), st.get('artist'), round(st.get('length') or 0), st.get('player_label'))
        if key != self.key:
            self.key, self.sums, self.cnt = key, [0.0] * SLOTS, [0] * SLOTS

    def feed_trace(self, st, bars):
        self.track(st)
        length = st.get('length') or 0
        if st.get('status') == 'Playing' and length > 0 and bars:
            i = min(SLOTS - 1, max(0, int(st.get('position', 0) / length * SLOTS)))
            self.sums[i] += sum(bars) / len(bars) / 100
            self.cnt[i] += 1

    def cover(self, title, artist):
        key = (title, artist, roles())
        s = self.covers.get(key)
        if s is None:
            if len(self.covers) > 8:
                self.covers.clear()
            s = self.covers[key] = make_cover(title, artist, ART[2])
        return s

    def art_tint(self, pb):
        if pb is not self.tint_for:
            self.tint_for, self.tint = pb, (dominant(pb) if pb is not None else None)
        return self.tint

    def spectrum(self, lo, hi, w, h):
        """The lit LED lattice for the whole strip, painted once per colour pair; bars clip it."""
        key = (lo, hi, w, h)
        if self.spec[0] != key:
            s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
            c = cairo.Context(s)
            g = cairo.LinearGradient(0, h, 0, 0)
            g.add_color_stop_rgb(0, *lo)
            g.add_color_stop_rgb(1, *hi)
            c.set_source(g)
            for y in range(h, 0, -4):
                c.rectangle(0, y - 3, w, 3)
            c.fill()
            s.flush()
            self.spec = (key, s)
        return self.spec[1]


def visible(clip, x, y, w, h):
    return clip is None or not (x > clip[2] or x + w < clip[0] or y > clip[3] or y + h < clip[1])


def draw(cr, st, art_pixbuf, fx):
    clip = cr.clip_extents()
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_rgba(0, 0, 0, 0)
    cr.paint()
    cr.set_operator(cairo.OPERATOR_OVER)

    chamfer(cr, 0.5, 0.5, W - 1, H - 1, 16)
    rgba(cr, INK, _THEME.alpha(0.80))
    cr.fill_preserve()
    rgba(cr, TEAL, 0.22)
    cr.set_line_width(1)
    cr.stroke()
    rgba(cr, RED, 0.9)
    cr.set_line_width(2)
    _THEME.corner(cr, W, H)
    cr.stroke()

    status = st.get('status')
    length, pos = st.get('length') or 0, st.get('position') or 0
    title, artist = st.get('title') or '', st.get('artist') or ''

    if visible(clip, 0, 0, DIV_X, BAR[1]):
        src = st.get('player_label') or ''
        k.head(cr, _THEME.label('NOW PLAYING'), L, HEAD_Y, sub=src.upper() or None)

        # art: the real cover, a generated one, or an empty frame
        ax, ay, asz = ART
        cr.save()
        chamfer(cr, ax, ay, asz, asz, 8)
        cr.clip()
        if art_pixbuf is not None:
            Gdk.cairo_set_source_pixbuf(cr, art_pixbuf, ax, ay)
            cr.paint()
        elif status:
            cr.set_source_surface(fx.cover(title, artist), ax, ay)
            cr.paint()
        else:
            rgba(cr, DIM, .08)
            cr.paint()
            rgba(cr, DIM, .25)
            cr.set_line_width(1)
            for d in range(-asz, asz, 8):
                cr.move_to(ax + d, ay + asz); cr.line_to(ax + d + asz, ay)
            cr.stroke()
        cr.restore()
        chamfer(cr, ax - .5, ay - .5, asz + 1, asz + 1, 8)
        rgba(cr, RED, .9)
        cr.set_line_width(1.5)
        cr.stroke()

        # title, artist, state
        if not status:
            k.text(cr, _THEME.label('NO SIGNAL'), TX, 68, 22, DIM, bold=True, font=FONT)
            k.text(cr, 'nothing playing right now', TX, 92, 15, DIM, font=FONT)
        else:
            k.text(cr, fit(cr, title or 'UNKNOWN TRACK', 22, FONT, True, TEXT_W), TX, 68, 22, TXT, bold=True, font=FONT)
            if artist:
                k.text(cr, fit(cr, artist, 15, FONT, False, TEXT_W), TX, 92, 15, DIM, font=FONT)
            k.pip(cr, TX + 4, 113, 'LIVE' if status == 'Playing' else 'IDLE')
            k.label(cr, status.upper(), TX + 16, 116)

        # transport
        hov = st.get('hover')
        for name, (bx, by, bw, bh) in BTNS.items():
            if not status:
                state = 'disabled'
            elif name == 'play':
                state = 'on'
            else:
                state = 'hover' if hov == name else 'idle'
            icon = ('pause' if status == 'Playing' else 'play') if name == 'play' else name
            k.button(cr, bx, by, bw, bh, state=state, icon=icon)
            if name == 'play' and hov == 'play' and status:
                chamfer(cr, bx - 1.5, by - 1.5, bw + 3, bh + 3, 6)
                rgba(cr, TXT, .7)
                cr.set_line_width(1)
                cr.stroke()

    # loudness trace (or the plain bar / live line when there is no length)
    bx, by, bw, bh = BAR
    if visible(clip, 0, by, W, bh):
        cy = TRACE_CY
        if status and length > 0:
            frac = min(1.0, pos / length)
            px = bx + bw * frac
            played = int(frac * SLOTS)
            vals = [s / c if c else 0 for s, c in zip(fx.sums, fx.cnt)]
            top = max(max(vals[:max(1, played)]), .08)
            for i in range(played):
                hh = max(.5, vals[i] / top * (bh / 2 - 2))
                x = bx + i * 4 + 2
                cr.move_to(x, cy - hh); cr.line_to(x, cy + hh)
            g = cairo.LinearGradient(bx, 0, bx + bw, 0)
            g.add_color_stop_rgb(0, *TEAL)
            g.add_color_stop_rgb(1, *RED)
            cr.set_source(g)
            cr.set_line_width(2)
            cr.stroke()
            rgba(cr, DIM, .35)
            cr.rectangle(px, cy - .5, bx + bw - px, 1)
            cr.fill()
            rgba(cr, TXT)
            cr.rectangle(px - 1, by, 2, bh)
            cr.fill()
            k.text(cr, fmt_t(pos), L, cy + 4, 10, TXT, alpha=.9)
            k.text(cr, fmt_t(length), R, cy + 4, 10, DIM, align='right')
        else:
            rgba(cr, DIM, .3)
            cr.rectangle(bx, cy - .5, bw, 1)
            cr.fill()
            if status:
                k.pip(cr, L + 4, cy, 'LIVE')
                k.label(cr, 'LIVE', L + 16, cy + 3, col=RED, bold=True)
            else:
                k.text(cr, '-:--', L, cy + 4, 10, DIM)
                k.text(cr, '-:--', R, cy + 4, 10, DIM, align='right')

    # spectrum
    x0, top, x1, base = VIS
    if visible(clip, DIV_X, top - 4, W - DIV_X, base - top + 8):
        if visible(clip, 0, 0, W, top):
            k.label(cr, '// AUDIO SPECTRUM', x0, HEAD_Y - 1, size=9)
        rgba(cr, TEAL, 0.10)
        for g in range(5):
            cr.rectangle(x0, int(top + (base - top) * g / 4) - (1 if g == 4 else 0), x1 - x0, 1)
        cr.fill()
        rgba(cr, RED, 0.5)
        cr.rectangle(DIV_X, top, 1, base - top)
        cr.fill()
        bars = st.get('bars') or [0] * 36
        n, gap = len(bars), 4
        bw2 = max(2, int((x1 - x0 + gap) / n) - gap)
        sx = x1 - (n * bw2 + (n - 1) * gap)               # right-aligned on the grid
        span = base - top - 4                              # room left for a cap at full scale
        tint = fx.art_tint(art_pixbuf)
        lo, hi = (mix(tint, TEAL, .2), mix(tint, RED, .45)) if tint else (TEAL, RED)
        lattice = fx.spectrum(lo, hi, x1 - x0, base - top)
        for i in range(n):                                 # unlit lattice
            cr.rectangle(sx + i * (bw2 + gap), top, bw2, base - top)
        cr.save()
        cr.clip()
        cr.set_source_surface(lattice, x0, top)
        cr.paint_with_alpha(.07)
        cr.restore()
        for i, v in enumerate(bars):                       # lit segments, whole 4 px steps
            hgt = max(4, int(min(100, v) / 100 * span / 4) * 4)
            cr.rectangle(sx + i * (bw2 + gap), base - hgt, bw2, hgt)
        cr.save()
        cr.clip()
        cr.set_source_surface(lattice, x0, top)
        cr.paint()
        cr.restore()
        peaks = fx.peaks if len(fx.peaks) == n else bars
        rgba(cr, TXT, .8)
        for i, p in enumerate(peaks):                      # peak caps
            cr.rectangle(sx + i * (bw2 + gap), base - max(4, min(100, p) / 100 * span) - 4, bw2, 2)
        cr.fill()


# ---------------------------------------------------------------- player state
def pc(*args):
    try:
        return subprocess.run(['playerctl', *args], capture_output=True, text=True, timeout=2).stdout.strip()
    except Exception:
        return ''


class PlayerState:
    """Polls playerctl in a background thread so the UI never blocks."""
    FMT = '{{status}}\t{{title}}\t{{artist}}\t{{mpris:length}}\t{{position}}\t{{mpris:artUrl}}\t{{playerName}}'

    def __init__(self):
        self.data = {}
        self.player = None
        self.lock = threading.Lock()
        threading.Thread(target=self.loop, daemon=True).start()

    def pick(self):
        players = [p for p in pc('-l').splitlines() if p]
        if not players:
            return None
        for p in players:                   # prefer whatever is playing right now
            if pc('-p', p, 'status') == 'Playing':
                return p
        return self.player if self.player in players else players[0]

    def refresh(self):
        p = self.pick()
        d = {}
        if p:
            out = pc('-p', p, 'metadata', '--format', self.FMT)
            parts = out.split('\t')
            if len(parts) == 7:
                status, title, artist, length, pos, art, name = parts
                clean = lambda x: ''.join(ch for ch in x if ch.isprintable())[:200]
                d = {'status': status if status in ('Playing', 'Paused') else None, 'title': clean(title),
                     'artist': clean(artist), 'length': int(length) / 1e6 if length.isdigit() else 0,
                     'position': int(pos) / 1e6 if pos.isdigit() else 0, 'art': art,
                     'player_label': 'RADIO' if name == 'nightcity-radio' else name}
        with self.lock:
            self.player = p
            self.data = d
            self.stamp = time.time()

    def loop(self):
        while True:
            self.refresh()
            time.sleep(1)

    def snapshot(self):
        with self.lock:
            d = dict(self.data)
            if d.get('status') == 'Playing' and d.get('length'):
                d['position'] = min(d['length'], d.get('position', 0) + time.time() - self.stamp)
            return d

    def command(self, *args):
        p = self.player
        def run():
            pc(*(['-p', p] if p else []), *args)
            self.refresh()
        threading.Thread(target=run, daemon=True).start()


def load_art(url, size):
    """file:// or https art -> square pixbuf (cached on disk); None when the track has none
    (the deck then paints a generated cover)."""
    path = None
    if url.startswith('file://'):
        path = urllib.request.url2pathname(url[7:])
    elif url.startswith('https://'):          # https only; never plain http
        os.makedirs(ART_CACHE, exist_ok=True)
        path = os.path.join(ART_CACHE, hashlib.sha1(url.encode()).hexdigest() + '.img')
        if not os.path.exists(path):
            try:
                with urllib.request.urlopen(url, timeout=5) as r:
                    ctype = r.headers.get('Content-Type', '')
                    data = r.read(MAX_ART + 1)
                if not ctype.startswith('image/') or len(data) > MAX_ART:
                    raise ValueError('not a small image')
                with open(path + '.tmp', 'wb') as f:
                    f.write(data)
                os.replace(path + '.tmp', path)
            except Exception:
                path = None
    for p in (path,):
        if p and os.path.exists(p):
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file(p)
                w, h = pb.get_width(), pb.get_height()
                s = min(w, h)
                pb = pb.new_subpixbuf((w - s) // 2, (h - s) // 2, s, s)
                return pb.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
            except Exception:
                continue
    return None


class Deck(Gtk.Window):
    def __init__(self):
        super().__init__(title='nightcity-deck')
        visual = self.get_screen().get_rgba_visual()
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
        self.shell = Shell(self, 'deck')         # placement, scale, minimize, right-click menu
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK
                        | Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.SCROLL_MASK)
        self.connect('draw', self.on_draw)
        self.connect('button-press-event', self.on_click)
        self.connect('motion-notify-event', self.on_motion)
        self.connect('leave-notify-event', self.on_leave)
        self.connect('destroy', Gtk.main_quit)
        self.ps = PlayerState()
        self.hover = None
        self.art_url = None
        self.art = None
        self.fx = Fx()
        self.full, self.last_bars = 0, None
        from nightcity_layout import Beat
        self.beat = Beat(12, self.tick)       # spectrum at 12 fps, on the shared frame grid

    def tick(self):
        # Only the spectrum strip moves 12 times a second, and only while there is sound;
        # title, time and progress refresh once a second. Less for the compositor to push.
        bars, now = read_bars(), time.time()
        self.fx.feed_peaks(bars, now)
        self.fx.feed_trace(self.ps.snapshot(), bars)
        if bars != self.last_bars or self.fx.falling(bars):
            x0, top, x1, base = VIS
            self.shell.queue_area(x0 - 2, top - 2, x1 - x0 + 4, base - top + 4)
        self.last_bars = bars
        if time.time() - self.full >= 1:
            self.full = time.time()
            self.queue_draw()
        return True

    def on_draw(self, _w, cr):
        st = self.ps.snapshot()
        url = st.get('art') or ''
        if url != self.art_url:
            self.art_url = url
            self.art = load_art(url, ART[2])
        self.fx.track(st)
        st['bars'] = self.last_bars if self.last_bars is not None else read_bars()
        st['hover'] = self.hover
        draw(cr, st, self.art, self.fx)
        return False

    def hit(self, x, y):
        for name, (bx, by, bw, bh) in BTNS.items():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                return name
        bx, by, bw, bh = BAR
        if bx <= x <= bx + bw and by - 6 <= y <= by + bh + 6:
            return 'bar'
        return None

    def on_click(self, _w, ev):
        if ev.button != 1:
            return True
        h = self.hit(ev.x, ev.y)
        if h == 'play':
            self.ps.command('play-pause')
        elif h == 'prev':
            self.ps.command('previous')
        elif h == 'next':
            self.ps.command('next')
        elif h == 'bar':
            st = self.ps.snapshot()
            if st.get('length'):
                frac = (ev.x - BAR[0]) / BAR[2]
                self.ps.command('position', '%.1f' % (frac * st['length']))
        return True

    def on_motion(self, _w, ev):
        h = self.hit(ev.x, ev.y)
        if h != self.hover:
            self.hover = h
            win = self.get_window()
            if win:
                win.set_cursor(Gdk.Cursor.new_from_name(win.get_display(), 'pointer') if h else None)
            self.redraw_controls()

    def on_leave(self, *_):
        if self.hover:
            self.hover = None
            self.redraw_controls()

    def redraw_controls(self):
        x, y = BTNS['prev'][:2]
        nx, _ny, nw, nh = BTNS['next']
        self.shell.queue_area(x - 4, y - 4, nx + nw - x + 8, nh + 8)


def fake_state(argv):
    """A made-up track for --render: no art (generated cover) unless --art PATH, a filled trace."""
    import random
    opt = lambda name, d=None: argv[argv.index(name) + 1] if name in argv[:-1] else d
    rnd = random.Random(3)
    live = '--live' in argv
    st = {'status': None if '--idle' in argv else 'Playing', 'title': opt('--title', 'Savage'),
          'artist': opt('--artist', 'Thy Behest'), 'length': 0 if live else 245, 'position': 96,
          'player_label': 'RADIO', 'hover': opt('--hover', 'next'),
          'bars': [max(2, int(70 * math.exp(-i / 14) + rnd.randint(0, 35))) for i in range(36)]}
    fx = Fx()
    fx.track(st)
    played = int(st['position'] / 245 * SLOTS)
    for i in range(played):                       # a song-shaped loudness curve
        lvl = .25 + .2 * math.sin(i / 9) + .25 * (i > 40) + rnd.uniform(-.08, .08)
        fx.sums[i], fx.cnt[i] = max(.02, lvl), 1
    fx.peaks = [min(100, b + rnd.choice((0, 4, 8, 14, 22))) for b in st['bars']]
    art = load_art('file://' + os.path.abspath(opt('--art')), ART[2]) if opt('--art') else None
    return st, fx, art



def _gray(cr):
    """PNG renders: greyscale text smoothing (sub-pixel smoothing smears coloured text on a transparent PNG)."""
    fo = cairo.FontOptions()
    fo.set_antialias(cairo.ANTIALIAS_GRAY)
    cr.set_font_options(fo)
    return cr

def main():
    if len(sys.argv) > 2 and sys.argv[1] == '--render':
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        st, fx, art = fake_state(sys.argv)
        cr = _gray(cairo.Context(s))
        draw(cr, st, art, fx)
        if '--bench' in sys.argv:                 # full-frame and spectrum-only (the 12 fps path)
            for label, area in (('full', None), ('spectrum', VIS)):
                t0 = time.perf_counter()
                for _ in range(50):
                    c = cairo.Context(s)
                    if area:
                        c.rectangle(area[0] - 2, area[1] - 2, area[2] - area[0] + 4, area[3] - area[1] + 4)
                        c.clip()
                    draw(c, st, art, fx)
                s.flush()
                print('%s: %.2f ms/frame' % (label, (time.perf_counter() - t0) / 50 * 1000))
            cr = cairo.Context(s)
            draw(cr, st, art, fx)
        s.write_to_png(sys.argv[2])
        return
    Deck().show_all()
    Gtk.main()


# Shared styling; widgets retain their behavior and reload tokens live.
sys.path.insert(0, os.path.expanduser('~/.local/share/nightcity-theme'))
from nightcity_theme import Theme
_THEME = Theme(globals())
from nightcity_kit import kit  # noqa: E402
k = kit(globals())

if __name__ == '__main__':
    main()

"""The theme wash: a new palette seeps down the desktop like dye.

When the theme changes, every widget is drawn twice for about a second: once in the new theme,
once in the old one. A soft front travels from the top of the monitor to the bottom; above it a
widget is already the new theme, below it still the old, and inside the front's soft band the
two are mixed pixel for pixel. The front is not a ruler: two slow waves make its edge drift like
ink, and since everything is measured in monitor pixels the front passes from one widget into
the next as one continuous flow. Nothing is drawn on top: no line, no glow, only the colour
changing.

All processes agree on the timing without talking to each other: the wash starts a fixed LEAD
after theme.json was written (its mtime), so each widget, whenever it notices, joins the same front.
"""
import math

import cairo
import numpy as np

LEAD = .35          # s after theme.json is written: every widget has noticed by then (they poll at 4 Hz)
DUR = 2.4           # s for the front to cross the monitor: slow enough to watch the colour flow
BAND = 620          # px: height of the soft mix between the two themes (a widget is mid-change for ~.7 s)
AMP = 38            # px: how far the front's edge drifts
STEP = 8            # mask resolution: one mask pixel per STEP x STEP screen pixels


def ease(p):
    """A steady pour: eases in and out over the first and last fifth, constant speed between,
    so no widget is rushed through."""
    p = min(1.0, max(0.0, p))
    k = .2
    if p < k:
        return p * p / (2 * k * (1 - k))
    if p > 1 - k:
        q = 1 - p
        return 1 - q * q / (2 * k * (1 - k))
    return (p - k / 2) / (1 - k)


def front(t, height):
    """The front's centre line, in monitor pixels, t seconds into the wash."""
    return -BAND + ease(t / DUR) * (height + 2 * BAND)


def old_alpha(xs, ys, t, height):
    """How much of the OLD theme shows at monitor coordinates (0 above the front, 1 below)."""
    f = front(t, height)
    wave = AMP * np.sin(xs / 190.0 + t * 2.1) + AMP * .55 * np.sin(xs / 83.0 - t * 2.9 + 1.3)
    v = np.clip((ys - f - wave) / BAND + .5, 0, 1)
    return v * v * (3 - 2 * v)


def mask(w, h, left, top, t, height, scale=1.0):
    """(pattern, pixels): a cairo pattern of the old theme's share over a widget w x h (its own pixels) whose top-left
    sits at (left, top) on the monitor; scale = widget pixels -> monitor pixels."""
    mw, mh = int(math.ceil(w * scale / STEP)) + 2, int(math.ceil(h * scale / STEP)) + 2
    xs = left + (np.arange(mw) - .5) * STEP
    ys = top + (np.arange(mh) - .5) * STEP
    a = old_alpha(xs[None, :], ys[:, None], t, height)
    stride = cairo.ImageSurface.format_stride_for_width(cairo.FORMAT_A8, mw)
    buf = np.zeros((mh, stride), dtype=np.uint8)
    buf[:, :mw] = (a * 255 + .5).astype(np.uint8)
    surf = cairo.ImageSurface.create_for_data(memoryview(buf), cairo.FORMAT_A8, mw, mh, stride)
    pat = cairo.SurfacePattern(surf)
    pat.set_filter(cairo.FILTER_BILINEAR)
    pat.set_extend(cairo.EXTEND_PAD)
    m = cairo.Matrix()
    m.scale(scale / STEP, scale / STEP)          # widget pixels -> mask pixels
    m.translate(STEP / scale * .5, STEP / scale * .5)
    pat.set_matrix(m)
    return pat, buf                              # keep buf alive as long as the pattern is used


def blend(cr, new, old, m):
    """Paint new, then pull old back in where the mask says: result = new*(1-m) + old*m.
    OPERATOR_SOURCE with a mask is exactly that mix, transparency included."""
    cr.save()
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source(new)
    cr.paint()
    cr.set_source(old)
    cr.mask(m[0])
    cr.restore()

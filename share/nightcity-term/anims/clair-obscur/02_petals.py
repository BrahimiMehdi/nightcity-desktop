"""PETALS — red and white petals falling through a single pool of lamplight, and settling."""
import numpy as np

TUMBLE = np.array(list("()|`',~"))


class Anim:
    name = 'PETALS'
    file = 'nocturne'
    fps = 12

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        rng = np.random.default_rng(7)
        n = 150
        self.x0 = rng.random(n) * cols
        self.y0 = rng.random(n) * rows
        self.depth = rng.random(n)                     # 0 far (small, slow) .. 1 near
        self.phase = rng.random(n) * 6.28
        self.white = rng.random(n) < 0.3
        self.settled = rng.random(cols)
        self.xs = np.arange(cols)

    def frame(self, t):
        rows, cols = self.rows, self.cols
        chars = np.full((rows, cols), ' ', dtype='<U1')
        colors = np.zeros((rows, cols), dtype=np.int16)
        lamp_x = cols * (0.42 + 0.12 * np.sin(t * 0.09))
        lamp_y = rows * 0.38

        # the lamplight itself, barely there
        yy, xx = np.mgrid[0:rows, 0:cols]
        glow = np.exp(-(((xx - lamp_x) / (cols * 0.22)) ** 2 + ((yy - lamp_y) / (rows * 0.42)) ** 2))
        haze = (glow > 0.55) & ((xx * 7 + yy * 13 + int(t * 2)) % 11 == 0)
        chars[haze] = '.'
        colors[haze] = 7

        speed = 1.2 + 2.6 * self.depth
        y = (self.y0 + t * speed) % (rows - 1)
        x = (self.x0 + t * (1.5 + 2.0 * self.depth) + np.sin(t * 0.8 + self.phase) * (1.5 + 2.5 * self.depth)) % cols
        xi, yi = x.astype(int), y.astype(int)
        lit = glow[yi, xi]
        turn = ((t * (1.0 + 1.5 * self.depth) + self.phase) % 6.28 / 6.28 * len(TUMBLE)).astype(int) % len(TUMBLE)
        glyph = np.where(self.depth > 0.75, np.where(turn % 2 == 0, '@', 'o'), TUMBLE[turn])
        level = np.clip((lit * 2.2 + self.depth * 1.2).astype(int), 0, 2)
        red = 4 + level
        white = np.where(level == 2, 11, np.where(level == 1, 10, 2))
        order = np.argsort(self.depth)                 # near petals are drawn over far ones
        chars[yi[order], xi[order]] = glyph[order]
        colors[yi[order], xi[order]] = np.where(self.white, white, red)[order]

        # what has settled: a drift along the floor, brightest under the lamp
        heap = self.settled + 0.25 * np.sin(self.xs * 0.21 + t * 0.05)
        floor = np.where(heap > 0.85, '*', np.where(heap > 0.55, ',', np.where(heap > 0.3, '.', '_')))
        under = np.exp(-((self.xs - lamp_x) / (cols * 0.25)) ** 2)
        chars[rows - 1, :] = floor
        colors[rows - 1, :] = np.where(heap > 0.55, np.where(self.settled > 0.9, 10, 4 + (under * 2.6).astype(int)), 1)
        return chars, colors

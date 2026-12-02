"""CLAIR-OBSCUR — heavy cloth in a dark room and one candle carried slowly past it.
Only what the flame reaches is drawn; the rest is left to the dark."""
import numpy as np

RAMP = np.array(list(' .·:;~=+*x#%@'))


class Anim:
    name = 'CLAIR-OBSCUR'
    file = 'étude'
    fps = 12

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        # picture coordinates with square units: a cell is about twice as tall as it is wide
        x = (np.arange(cols) - cols / 2) / rows * 0.52
        y = (np.arange(rows) - rows / 2) / rows
        self.u, self.v = np.meshgrid(x, y)

    def cloth(self, u, v, t):
        gather = 0.30 * np.sin(v * 1.8 + 0.6) + 0.10 * np.sin(u * 1.3 + v * 0.7)
        x = u + gather + 0.04 * np.sin(t * 0.25 + v * 2.0)
        a = np.sin(x * 7.0)
        b = np.sin(x * 15.0 + 1.7 + 0.8 * np.sin(v * 2.2))
        sag = np.sin(v * 9.0 + 2.5 * np.sin(x * 2.4) + t * 0.08)
        return (0.5 + 0.5 * a) ** 1.4 * 0.62 + (0.5 + 0.5 * b) * 0.16 + (0.5 + 0.5 * sag) * 0.10

    def frame(self, t):
        u, v = self.u, self.v
        h = self.cloth(u, v, t)
        e = 0.01
        nx = (h - self.cloth(u + e, v, t)) / e
        ny = (h - self.cloth(u, v + e, t)) / e
        nz = 1.3
        norm = np.sqrt(nx * nx + ny * ny + nz * nz)

        fx = 0.75 * np.sin(t * 0.13)
        fy = 0.10 * np.sin(t * 0.21 + 1.0) - 0.05
        flick = 0.90 + 0.07 * np.sin(t * 9.0) + 0.04 * np.sin(t * 23.0 + 1.3)
        lx, ly, lz = fx - u, fy - v, 0.34 - h * 0.1
        dist = np.sqrt(lx * lx + ly * ly + lz * lz)
        diff = np.clip((nx * lx + ny * ly + nz * lz) / (norm * dist), 0, 1)
        val = np.clip(diff * flick / (1.0 + 3.6 * dist * dist) * 1.9, 0, 1)

        chars = RAMP[(val * (len(RAMP) - 1)).astype(int)]
        # velvet in the half-light, gilt where it is lit, bare white on the ridges facing the flame
        colors = np.where(val < 0.07, 0,
                 np.where(val < 0.20, 4, np.where(val < 0.34, 5,
                 np.where(val < 0.50, 7, np.where(val < 0.68, 8, np.where(val < 0.84, 9, 11)))))).astype(np.int16)
        chars = np.where(colors == 0, ' ', chars)

        # the candle
        cx = int(np.clip((fx / 0.52 * self.rows) + self.cols / 2, 1, self.cols - 2))
        cy = int(np.clip(fy * self.rows + self.rows / 2, 2, self.rows - 3))
        for dy, ch, col in ((-1, "'" if int(t * 7) % 3 else '`', 13), (0, '(' if int(t * 5) % 2 else ')', 11),
                            (1, '|', 10), (2, '|', 3)):
            chars[cy + dy, cx] = ch
            colors[cy + dy, cx] = col
        return chars, colors

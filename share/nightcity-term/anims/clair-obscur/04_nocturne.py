"""NOCTURNE — five gilt lines of a stave, bowed by whatever is playing (the same spectrum the
HUD equaliser reads). In silence it only breathes."""
import os
import time

import numpy as np

CAVA = '/tmp/conky-cava.txt'
LINE = np.array(['_', '-', '¯'])              # low, middle and high in the cell


class Anim:
    name = 'NOCTURNE'
    file = 'opus 33 · for strings'
    fps = 15

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.x = np.arange(cols)
        self.u = self.x / cols
        self.bands = np.zeros(cols)
        rng = np.random.default_rng(4)
        self.notes = rng.random((9, 3))
        self.motes = rng.random((40, 3))

    def spectrum(self):
        """The cava frame stretched across the columns, 0..1; zeros when nothing plays."""
        try:
            if time.time() - os.stat(CAVA).st_mtime < 2:
                raw = [int(v) / 100 for v in open(CAVA).read().strip().strip(';').split(';') if v]
                if raw:
                    return np.interp(self.u, np.linspace(0, 1, len(raw)), np.clip(raw, 0, 1))
        except (OSError, ValueError):
            pass
        return np.zeros(self.cols)

    def frame(self, t):
        rows, cols = self.rows, self.cols
        chars = np.full((rows, cols), ' ', dtype='<U1')
        colors = np.zeros((rows, cols), dtype=np.int16)
        new = self.spectrum()
        self.bands = np.where(new > self.bands, new, self.bands + (new - self.bands) * 0.15)
        taper = np.clip(self.u / 0.14, 0, 1) * np.clip((1 - self.u) / 0.14, 0, 1)
        swell = (1.0 + self.bands * 6.0) * taper

        mx = ((self.motes[:, 0] * cols + t * (0.5 + self.motes[:, 2])) % cols).astype(int)
        my = ((self.motes[:, 1] * rows + np.sin(t * 0.3 + self.motes[:, 2] * 9) * 2) % rows).astype(int)
        chars[my, mx] = '.'
        colors[my, mx] = 1

        ys = []
        for k in range(5):
            ph = t * (0.55 + 0.05 * k) + k * 0.6
            y = rows / 2 + (k - 2) * 3.0 + swell * (np.sin(self.u * 7.0 + ph) + 0.25 * np.sin(self.u * 13.0 - ph * 1.3 + k))
            ys.append(y)
            yi = np.clip(np.floor(y).astype(int), 0, rows - 1)
            sub = np.clip(((1 - (y - np.floor(y))) * 3).astype(int), 0, 2)     # where in the cell the line passes
            chars[yi, self.x] = LINE[sub]
            loud = self.bands > 0.45
            colors[yi, self.x] = np.where(loud, 11, np.where(taper > 0.5, 9, 7))

        # notes carried along the lines, each with its stem
        for i, (seed, speed, line) in enumerate(self.notes):
            k = int(line * 5) % 5
            nx = int((seed * cols + t * (2.0 + 3.0 * speed)) % cols)
            ny = int(np.clip(np.floor(ys[k][nx]), 3, rows - 1))
            chars[ny, nx] = 'o' if i % 3 else '@'
            colors[ny, nx] = 11
            for s in (1, 2, 3):
                chars[ny - s, min(cols - 1, nx + 1)] = '|'
                colors[ny - s, min(cols - 1, nx + 1)] = 10 if s < 3 else 3
            if i % 2 == 0:
                chars[ny - 3, min(cols - 1, nx + 2)] = '\\'
                colors[ny - 3, min(cols - 1, nx + 2)] = 10
        return chars, colors

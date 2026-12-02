"""THE NUMBER — a great gilt numeral is painted in, stands a while, then comes apart into petals
from one side and is carried off on the wind. The next one is one less."""
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

RAMP = np.array(list(' .:;+*#%@'))
PETALS = np.array(list("@*o(`',.·"))        # a petal, from whole to a speck
CYCLE, PAINT, HOLD, FADE = 36.0, 5.0, 10.0, 16.0


def face():
    try:
        out = subprocess.run(['fc-match', '-f', '%{file}', 'Playfair Display:bold'],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        return out or None
    except (OSError, subprocess.SubprocessError):
        return None


class Anim:
    name = 'THE NUMBER'
    file = 'acte I'
    fps = 12

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.font = face()
        self.cache = {}
        rng = np.random.default_rng(33)
        self.h1 = rng.random((rows, cols))
        self.h2 = rng.random((rows, cols))
        self.h3 = rng.random((rows, cols))
        # low-frequency noise: the order in which the numeral is painted and, later, taken
        coarse = rng.random((rows // 4 + 2, cols // 8 + 2)).astype('f4')
        self.order = np.asarray(Image.fromarray(coarse, 'F').resize((cols, rows), Image.BICUBIC))
        self.xs = np.arange(cols)[None, :].repeat(rows, 0)
        self.ys = np.arange(rows)[:, None].repeat(cols, 1)
        self.dust = rng.random((60, 3))

    def numeral(self, n):
        """Coverage 0..1 of each cell by the digits of n, set in a display serif."""
        if n not in self.cache:
            w, h = self.cols * 2, self.rows * 4          # cells are about twice as tall as wide
            img = Image.new('L', (w, h), 0)
            draw = ImageDraw.Draw(img)
            try:
                font = ImageFont.truetype(self.font, int(h * 0.92)) if self.font else ImageFont.load_default()
            except OSError:
                font = ImageFont.load_default()
            box = draw.textbbox((0, 0), str(n), font=font)
            draw.text(((w - box[2] - box[0]) / 2, (h - box[3] - box[1]) / 2), str(n), fill=255, font=font)
            a = np.asarray(img, dtype='f4') / 255
            self.cache = {n: a.reshape(self.rows, 4, self.cols, 2).mean(axis=(1, 3))}
        return self.cache[n]

    def frame(self, t):
        rows, cols = self.rows, self.cols
        chars = np.full((rows, cols), ' ', dtype='<U1')
        colors = np.zeros((rows, cols), dtype=np.int16)
        cycle, tc = int(t // CYCLE), t % CYCLE
        d = self.numeral(33 - cycle % 33)
        ink = d > 0.12

        # dust hanging in the air
        dx = ((self.dust[:, 0] * cols + t * (0.6 + self.dust[:, 2])) % cols).astype(int)
        dy = ((self.dust[:, 1] * rows - t * 0.25 * self.dust[:, 2]) % rows).astype(int)
        chars[dy, dx] = '.'
        colors[dy, dx] = 1

        # when each cell is painted, and when the wind reaches it (left to right, raggedly)
        painted_at = (self.order * 0.6 + self.ys / rows * 0.4) * PAINT
        taken_at = PAINT + HOLD + (self.order * 0.35 + self.xs / cols * 0.65) * FADE
        age = tc - taken_at
        still = ink & (tc >= painted_at) & (age < 0)

        # the numeral: gilt, heavier where the stroke is full, with a slow glint crossing it
        level = np.clip((d * (len(RAMP) - 1)).astype(int), 1, len(RAMP) - 1)
        glint = np.abs(((self.xs + self.ys * 2) / cols - (t * 0.12) % 1.6 + 0.3)) < 0.03
        col = np.where(d > 0.75, 9, np.where(d > 0.4, 8, 7))
        col = np.where(glint & (d > 0.5), 11, col)
        col = np.where(tc - painted_at < 0.5, 11, col)                 # wet paint
        col = np.where(age > -0.7, 13, col)                            # the edge that is about to go
        chars[still] = RAMP[level][still]
        colors[still] = col[still]

        # what has been taken: each cell becomes a petal and leaves
        gone = ink & (age >= 0) & (age < 7)
        a = age[gone]
        h1, h2, h3 = self.h1[gone], self.h2[gone], self.h3[gone]
        px = self.xs[gone] + a * (4.0 + 5.0 * h1) + np.sin(a * 1.7 + h2 * 6.28) * 1.5
        py = self.ys[gone] - a * (0.9 + 1.6 * h2) + np.sin(a * 1.1 + h1 * 6.28) * 0.8
        keep = (px >= 0) & (px < cols) & (py >= 0) & (py < rows) & (h3 < 0.55 + 0.45 * (a < 1.2))
        px, py, a, h1 = px[keep].astype(int), py[keep].astype(int), a[keep], h1[keep]
        stage = np.clip((a / 7 * len(PETALS)).astype(int), 0, len(PETALS) - 1)
        chars[py, px] = PETALS[stage]
        fade = np.clip((a / 2.4).astype(int), 0, 2)
        colors[py, px] = np.where(h1 < 0.62, 6 - fade, np.where(fade == 0, 11, np.where(fade == 1, 10, 2)))
        return chars, colors

"""SIGNAL — calm ASCII log-spiral vortex (galaxy / smoke) drifting in red and teal, with a
slow frequency readout. Inspired by the ASCII spiral and smoke pins."""
import numpy as np

RAMP = np.array(list(' .,:;-=+*#%@'))


class Anim:
    name = 'SIGNAL'
    file = 'vortex.sh'
    fps = 12

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        s = rows * 14 / 2
        x = (np.arange(cols) - cols / 2 + 0.5) * 7 / s
        y = (np.arange(rows) - rows / 2 + 0.5) * 14 / s
        self.u, self.v = np.meshgrid(x, y)
        self.r = np.hypot(self.u, self.v)
        self.a = np.arctan2(self.v, self.u)
        self.lr = np.log(self.r + 0.05)

    def frame(self, t):
        u, v, r = self.u, self.v, self.r
        val = np.sin(self.a * 2 + self.lr * 5 - t * 0.9) * 0.5 + 0.5
        val *= np.exp(-r * 1.5)
        val += 0.12 * np.sin(u * 6 + t) * np.sin(v * 7 - t * 0.8) * np.exp(-r * 1.6)
        val = np.clip(val * 2.0, 0, 1)
        idx = (val * (len(RAMP) - 1)).astype(int)
        chars = RAMP[idx]
        colors = np.zeros(u.shape, dtype=np.int16)
        core = r < 0.55
        lvl = np.clip((val * 3).astype(int), 0, 2)
        colors[core] = (7 + lvl)[core]
        colors[~core] = (4 + lvl)[~core]
        colors[val < 0.14] = 0
        chars = np.where(val < 0.14, ' ', chars)
        # bright pulse ring travelling outwards
        ring = np.abs(r - (t * 0.35) % 2.2) < 0.03
        colors[ring & (val > 0.1)] = 11

        rows, cols = self.rows, self.cols
        line = 'FREQ 103.3 MHz   SNR %4.1f dB   DRIFT %+.3f' % (18 + 4 * np.sin(t * 0.4), np.sin(t * 0.2) * 0.02)
        for i, ch in enumerate(line):
            if i + 2 < cols:
                chars[rows - 2, i + 2] = ch
                colors[rows - 2, i + 2] = 3
        return chars, colors

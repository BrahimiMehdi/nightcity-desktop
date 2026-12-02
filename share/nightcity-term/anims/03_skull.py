"""DAEMON — a rotating 3D skull ray-marched into dot-matrix ASCII (numpy SDF), with glitch
slices and a daemon status log. Inspired by the ASCII-skull pins."""
import numpy as np

RAMP = np.array(list(' .:-=+*#%@'))


def smin(a, b, k):
    h = np.clip(k - np.abs(a - b), 0, None) / k
    return np.minimum(a, b) - h * h * k * 0.25


def sd_skull(x, y, z):
    ax = np.abs(x)
    d = np.sqrt(x * x + (y - 0.25) ** 2 + (z * 0.95) ** 2) - 0.62                      # cranium
    jw = 0.24 + (y + 0.42) * 0.35
    jaw = np.maximum(np.maximum(ax - jw, np.abs(y + 0.42) - 0.22), np.abs(z - 0.18) - 0.32) - 0.06
    d = smin(d, jaw, 0.25)
    cheek = np.sqrt((ax - 0.30) ** 2 + (y + 0.05) ** 2 + (z - 0.25) ** 2) - 0.25
    d = smin(d, cheek, 0.2)
    eye = np.sqrt((ax - 0.22) ** 2 + (y - 0.02) ** 2 + (z - 0.50) ** 2) - 0.19
    d = np.maximum(d, -eye)
    mouth = np.maximum(np.maximum(ax - 0.22, np.abs(y + 0.40) - 0.025), -(z - 0.35))
    d = np.maximum(d, -mouth)
    nose = np.maximum(np.maximum(ax - 0.06 + (y + 0.18) * 0.3, np.abs(y + 0.18) - 0.09), np.abs(z - 0.6) - 0.2)
    return np.maximum(d, -nose)


class Anim:
    name = 'DAEMON'
    file = 'skull.obj'
    fps = 12

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        s = rows * 14 / 2 / 1.05
        x = (np.arange(cols) - cols / 2 + 0.5) * 7 / s
        y = -(np.arange(rows) - rows / 2 + 0.5) * 14 / s
        self.u, self.v = np.meshgrid(x, y)
        self.rng = np.random.default_rng()
        self.log = ['> injecting daemon: CYBERPSYCHOSIS.dmn', '> bypassing ICE layer 3 ... OK',
                    '> rerouting through Afterlife node', '> cyberware malfunction queued',
                    '> trace: NETWATCH // 00:00:41', '> upload complete. disconnect.']

    def sdf(self, x, y, z, ca, sa):
        rx = x * ca - z * sa
        rz = x * sa + z * ca
        return sd_skull(rx, y, -rz)

    def frame(self, t):
        rows, cols = self.rows, self.cols
        a = np.sin(t * 0.5) * 0.6
        ca, sa = np.cos(a), np.sin(a)
        u = self.u.copy()
        if self.rng.random() < 0.18:                         # glitch slice
            r0 = self.rng.integers(0, rows - 2)
            u[r0:r0 + self.rng.integers(1, 3)] += self.rng.uniform(-0.25, 0.25)
        v = self.v
        tt = np.zeros_like(u)
        hit = np.zeros(u.shape, bool)
        for _ in range(42):
            d = self.sdf(u, v, -3 + tt, ca, sa)
            hit |= d < 0.004
            tt = np.where(hit, tt, tt + d)
            if np.all(hit | (tt > 6)):
                break
        hit &= tt < 6
        chars = np.full(u.shape, ' ', dtype='<U1')
        colors = np.zeros(u.shape, dtype=np.int16)
        if hit.any():
            px, py, pz = u[hit], v[hit], -3 + tt[hit]
            e = 0.01
            nx = self.sdf(px + e, py, pz, ca, sa) - self.sdf(px - e, py, pz, ca, sa)
            ny = self.sdf(px, py + e, pz, ca, sa) - self.sdf(px, py - e, pz, ca, sa)
            nz = self.sdf(px, py, pz + e, ca, sa) - self.sdf(px, py, pz - e, ca, sa)
            nl = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-9
            lum = np.clip((-nx * 0.45 + ny * 0.45 - nz * 0.77) / nl, 0, 1)
            idx = np.clip((1 + lum * (len(RAMP) - 1)).astype(int), 1, len(RAMP) - 1)
            chars[hit] = RAMP[idx]
            col = np.where(lum > 0.62, 6, np.where(lum > 0.4, 9, np.where(lum > 0.2, 8, 7)))
            colors[hit] = col
        # eye glow when the daemon "activates"
        if (t % 6) > 4.5:
            glow = hit & (colors <= 8) & (np.abs(self.v - 0.02) < 0.12) & (np.abs(np.abs(self.u) - 0.22) < 0.2)
            colors[glow] = 9
        # sparse background dust
        dust = (~hit) & (self.rng.random(u.shape) < 0.004)
        chars[dust] = '.'
        colors[dust] = 1

        def put(r, c, s, colr):
            for i, ch in enumerate(s):
                if 0 <= c + i < cols and 0 <= r < rows:
                    chars[r, c + i] = ch
                    colors[r, c + i] = colr

        shown = int(t * 0.9) % (len(self.log) + 3)
        for i, line in enumerate(self.log[:shown]):
            put(rows - 2 - min(shown, len(self.log)) + i, 2, line, 5 if i < shown - 1 else 9)
        put(1, cols - 22, 'ROT %+.2f RAD' % a, 3)
        put(2, cols - 22, 'POLY  ASCII/SDF', 3)
        return chars, colors

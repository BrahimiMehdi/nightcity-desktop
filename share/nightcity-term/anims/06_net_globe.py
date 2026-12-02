"""NET_GLOBE - rotating ASCII planet (procedural continents, graticule) with data packets
flying along lifted great-circle arcs between Net nodes, plus a node / traffic panel."""
import numpy as np

TAU = 2 * np.pi
LAND = np.array(list('.:-=+*#%'))


def put(ch, co, r, c, s, col):
    rows, cols = ch.shape
    if not (0 <= r < rows) or c >= cols:
        return
    s = s[:max(0, cols - c)]
    if c < 0:
        s, c = s[-c:], 0
    if s:
        ch[r, c:c + len(s)] = list(s)
        co[r, c:c + len(s)] = col


def rot(spin, tilt):
    cs, ss = np.cos(spin), np.sin(spin)
    ct, st = np.cos(tilt), np.sin(tilt)
    ry = np.array([[cs, 0, ss], [0, 1, 0], [-ss, 0, cs]])
    rx = np.array([[1, 0, 0], [0, ct, -st], [0, st, ct]])
    return rx @ ry            # world -> view


class Anim:
    name = 'NET_GLOBE'
    file = 'net.map'
    fps = 12

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.R = min(rows / 2 - 1.5, cols / 4.6)        # radius in rows; x radius = 2R cols
        self.cx = 2 * self.R + 4
        self.cy = (rows - 1) / 2
        yy, xx = np.mgrid[0:rows, 0:cols].astype(float)
        self.nx = (xx - self.cx) / (2 * self.R)
        self.ny = -(yy - self.cy) / self.R
        rr = self.nx ** 2 + self.ny ** 2
        self.disc = rr <= 1.0
        self.nz = np.sqrt(np.clip(1 - rr, 0, 1))
        rad = np.sqrt(rr)
        self.atmo = (rad > 1.0) & (rad < 1.0 + 1.3 / self.R)
        self.limb = self.disc & (rad > 1.0 - 0.9 / self.R)
        self.xs = np.nonzero(self.disc)
        rng = np.random.default_rng(77)
        # continent field: sum of random plane waves on the unit sphere (rotation-consistent)
        k = rng.normal(size=(14, 3))
        k /= np.linalg.norm(k, axis=1, keepdims=True)
        self.k = k * rng.uniform(2.0, 5.5, (14, 1))
        self.ph = rng.uniform(0, TAU, 14)
        self.amp = rng.uniform(0.4, 1.0, 14)
        # Net nodes placed on land
        cand = rng.normal(size=(4000, 3))
        cand /= np.linalg.norm(cand, axis=1, keepdims=True)
        f = self.field(cand)
        cand = cand[(f > 0.38) & (np.abs(cand[:, 1]) < 0.75)]
        nodes = [cand[0]]
        for p in cand[1:]:
            if all(np.dot(p, q) < 0.8 for q in nodes):
                nodes.append(p)
            if len(nodes) == 8:
                break
        self.nodes = np.array(nodes)
        self.names = ['NIGHT_CITY', 'TOKYO', 'NUSA.DC', 'NOVOSIBIRSK', 'NEW_PARIS', 'HONG_KONG', 'RIO', 'LAGOS'][:len(nodes)]
        n = len(nodes)
        pairs = [(i, j) for i in range(n) for j in range(n) if i < j and np.dot(nodes[i], nodes[j]) > -0.4]
        rng.shuffle(pairs)
        self.pairs = pairs[:7]
        self.s = np.linspace(0, 1, 70)
        self.tilt = 0.38
        self.light = np.array([-0.55, 0.45, 0.70])
        self.light /= np.linalg.norm(self.light)

    def field(self, p):
        return (np.sin(p @ self.k.T + self.ph) * self.amp).sum(-1) / self.amp.sum() * 3.0

    def proj(self, v):
        """view-space points (n,3) -> (row, col, visible)"""
        col = np.rint(self.cx + v[:, 0] * 2 * self.R).astype(int)
        row = np.rint(self.cy - v[:, 1] * self.R).astype(int)
        vis = (v[:, 2] > 0) | (v[:, 0] ** 2 + v[:, 1] ** 2 > 1.0)
        ok = vis & (row >= 0) & (row < self.rows) & (col >= 0) & (col < self.cols)
        return row, col, ok

    def frame(self, t):
        rows, cols = self.rows, self.cols
        ch = np.full((rows, cols), ' ', dtype='<U1')
        co = np.zeros((rows, cols), np.int16)
        M = rot(t * 0.22, self.tilt)

        # surface
        r_, c_ = self.xs
        view = np.stack([self.nx[r_, c_], self.ny[r_, c_], self.nz[r_, c_]], -1)
        world = view @ M                     # M.T @ v  for each row
        f = self.field(world)
        lam = np.clip(view @ self.light, 0, 1)
        lat = np.degrees(np.arcsin(np.clip(world[:, 1], -1, 1)))
        lon = np.degrees(np.arctan2(world[:, 0], world[:, 2]))
        land = f > 0.3
        grid = (np.abs(np.mod(lat + 7.5, 15) - 7.5) < 1.6) | (np.abs(np.mod(lon + 7.5, 15) - 7.5) < 1.2 / np.maximum(np.cos(np.radians(lat)), 0.2))
        # ocean graticule
        g = ~land & grid
        ch[r_[g], c_[g]] = '.'
        co[r_[g], c_[g]] = np.where(lam[g] > 0.45, 4, 1)
        # land: shaded ramp, teal; dark side red-dim (city lights)
        li = np.clip((lam * 7.9).astype(int), 0, 7)
        ch[r_[land], c_[land]] = LAND[li[land]]
        co[r_[land], c_[land]] = np.where(lam[land] > 0.6, 6, np.where(lam[land] > 0.3, 5, 4))
        night = land & (lam < 0.15)
        ch[r_[night], c_[night]] = '.'
        co[r_[night], c_[night]] = 1
        sparkle = night & (np.sin(world[:, 0] * 91 + world[:, 1] * 57 + world[:, 2] * 33) > 0.7)
        ch[r_[sparkle], c_[sparkle]] = '+'
        co[r_[sparkle], c_[sparkle]] = 8
        # limb + atmosphere
        co[self.limb] = np.where(co[self.limb] == 0, 7, co[self.limb])
        ch[self.limb & (ch == ' ')] = '.'
        ch[self.atmo] = '.'
        co[self.atmo] = 7
        # scanline sweep (horizontal band moving down the planet)
        band = int((t * 6) % (rows + 10)) - 5
        if 0 <= band < rows:
            m = self.disc[band] & (co[band] > 0)
            co[band, m] = np.where(co[band, m] >= 4, 6, 3)

        # nodes and arcs
        nodes_v = self.nodes @ M.T
        traffic = 0
        for k, (i, j) in enumerate(self.pairs):
            a, b = self.nodes[i], self.nodes[j]
            om = np.arccos(np.clip(np.dot(a, b), -1, 1))
            s = self.s
            pts = (np.sin((1 - s) * om)[:, None] * a + np.sin(s * om)[:, None] * b) / np.sin(om)
            pts *= (1 + 0.07 * om * np.sin(np.pi * s))[:, None]
            v = pts @ M.T
            rr, cc, ok = self.proj(v)
            phase = (t * 0.35 + k * 0.37) % 1.6       # packet runs 0..1 then rests
            head = phase
            draw = ok & (s <= head) & (s > head - 0.45)
            ch[rr[draw], cc[draw]] = '.'
            co[rr[draw], cc[draw]] = 5
            if head <= 1:
                hi = int(head * (len(s) - 1))
                for d, (c, col) in enumerate((('@', 9), ('*', 9), ('*', 8), ('-', 8))):
                    q = hi - d * 2
                    if q >= 0 and ok[q]:
                        ch[rr[q], cc[q]] = c
                        co[rr[q], cc[q]] = col
                traffic += 1
        rr, cc, ok = self.proj(nodes_v)
        front = nodes_v[:, 2] > 0
        for i in range(len(self.nodes)):
            if ok[i] and front[i]:
                pulse = int(t * 3 + i) % 3 == 0
                put(ch, co, rr[i], cc[i] - 1, '[' + ('#' if pulse else 'o') + ']', 9 if pulse else 8)
                put(ch, co, rr[i] - 1, cc[i] + 2, self.names[i], 3)

        # right panel
        px = int(self.cx + 2 * self.R + 8)
        if px < cols - 24:
            put(ch, co, 1, px, 'NET TOPOLOGY // OLD-NET MIRROR', 9)
            put(ch, co, 2, px, '-' * min(44, cols - px - 1), 7)
            put(ch, co, 3, px, 'ROT %06.2f  TILT %4.1f  NODES %d' % (np.degrees(t * 0.22) % 360, np.degrees(self.tilt), len(self.nodes)), 5)
            put(ch, co, 5, px, 'NODE          LAT     LON    LINK', 3)
            for i, p in enumerate(self.nodes):
                la = np.degrees(np.arcsin(p[1]))
                lo = np.degrees(np.arctan2(p[0], p[2]))
                up = front[i]
                st = 'UP ' if up else 'DARK'
                line = '%-12s %+06.1f  %+07.1f  %s' % (self.names[i], la, lo, st)
                put(ch, co, 6 + i, px, line, 6 if up else 1)
            y = 7 + len(self.nodes)
            put(ch, co, y, px, 'PACKETS IN FLIGHT  %d' % traffic, 8)
            # bandwidth graph (block sparkline, 2 rows)
            xs = np.arange(44)
            v = 0.5 + 0.3 * np.sin(xs * 0.35 - t * 2.1) + 0.2 * np.sin(xs * 1.13 + t * 3.7)
            lv = np.clip((v * 15).astype(int), 0, 15)
            blocks = ' ▁▂▃▄▅▆▇█'
            top = ''.join(blocks[max(0, min(8, l - 8))] for l in lv)
            bot = ''.join(blocks[min(8, l)] for l in lv)
            put(ch, co, rows - 7, px, 'BANDWIDTH  %5.1f PB/s' % (40 + 9 * v[0]), 3)
            put(ch, co, rows - 6, px, top, 9)
            put(ch, co, rows - 5, px, bot, 8)
            put(ch, co, rows - 3, px, 'route: NC>>' + self.names[int(t / 3) % len(self.names)] + ' via relay.%02d' % (int(t / 3) * 7 % 64), 4)
            put(ch, co, rows - 2, px, '> netwatch_mirror --live _'[:25 + int(t * 2) % 2], 4)
        return ch, co

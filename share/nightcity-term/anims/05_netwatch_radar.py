"""NETWATCH_RADAR - phosphor radar sweep over a sparse return field, with tracked blips
and a contact log. Cells are 7x14 px, so y distances are doubled for round rings."""
import numpy as np

TAU = 2 * np.pi
RAMP = np.array(list(' .:-=+*#'))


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


class Anim:
    name = 'NETWATCH_RADAR'
    file = 'scan.bin'
    fps = 15

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.R = min(rows / 2 - 1, cols / 4.4) * 2          # radius in column units
        self.cx = self.R + 3
        self.cy = (rows - 1) / 2
        yy, xx = np.mgrid[0:rows, 0:cols].astype(float)
        dx, dy = xx - self.cx, (yy - self.cy) * 2
        self.r = np.hypot(dx, dy)
        self.th = np.mod(np.arctan2(dy, dx), TAU)
        self.inside = self.r <= self.R
        rng = np.random.default_rng(2077)
        # static "terrain" returns: sparse speckle, clumped by low-frequency noise
        clump = (np.sin(xx * 0.21 + 1.3) * np.cos(yy * 0.47 - 0.4) + np.sin(xx * 0.07 - yy * 0.31)) * 0.5
        self.ret = self.inside & (rng.random((rows, cols)) < 0.10 + 0.22 * (clump > 0.35))
        self.ret &= self.r > 3
        # rings / crosshair
        # ring tolerance grows where the ring runs horizontally (rows are 2 units apart)
        tol = 0.5 * np.abs(np.cos(self.th)) + 1.0 * np.abs(np.sin(self.th)) + 0.05
        ring = np.zeros((rows, cols), bool)
        for k in (0.33, 0.66):
            ring |= np.abs(self.r - self.R * k) < tol
        self.ring = ring & self.inside & (np.mod(xx, 2) == 0)
        self.edge = np.abs(self.r - self.R) < tol
        self.cross = self.inside & ((np.abs(dy) < 0.6) | (np.abs(dx) < 0.5))
        # blips: polar orbit around the scope
        n = 9
        self.b_r = rng.uniform(0.18, 0.92, n) * self.R
        self.b_a = rng.uniform(0, TAU, n)
        self.b_w = rng.uniform(-0.05, 0.05, n)
        self.b_dr = rng.uniform(-0.4, 0.4, n)
        self.b_hostile = np.array([1, 0, 0, 1, 0, 0, 1, 0, 0], bool)
        tags = ['MAXTAC', 'AV-4', 'NCPD', 'DMN.ICE', 'DELAMAIN', 'TRAUMA', 'WRAITH', 'ARASAKA', 'NOMAD']
        self.b_tag = tags
        self.b_id = ['%02X%02X' % tuple(rng.integers(0, 256, 2)) for _ in range(n)]
        self.speed = 0.9  # rad/s

    def blips(self, t):
        a = np.mod(self.b_a + self.b_w * t, TAU)
        r = np.clip(self.b_r + self.b_dr * np.sin(t * 0.13 + self.b_a), 4, self.R - 2)
        return a, r

    def frame(self, t):
        rows, cols = self.rows, self.cols
        ch = np.full((rows, cols), ' ', dtype='<U1')
        co = np.zeros((rows, cols), np.int16)
        sweep = np.mod(t * self.speed, TAU)
        lag = np.mod(sweep - self.th, TAU)                  # radians since beam passed
        dec = np.exp(-lag / 0.85)

        # grid layers
        co[self.ring] = 1; ch[self.ring] = '.'
        co[self.cross] = 1; ch[self.cross] = np.where(np.abs((np.indices((rows, cols))[0] - self.cy)) < 0.6, '-', ':')[self.cross]
        co[self.edge] = 4; ch[self.edge] = '.'

        # phosphor trail on the return field
        m = self.ret & (dec > 0.13)
        lvl = np.clip((dec * 7.5).astype(int), 1, 7)
        ch[m] = RAMP[lvl[m]]
        co[m] = np.where(dec[m] > 0.55, 6, np.where(dec[m] > 0.22, 5, 4))

        # beam line
        ahead = np.cos(self.th - sweep) > 0
        beam = self.inside & ahead & (np.abs(self.r * np.sin(self.th - sweep)) < 0.55 + 0.5 * np.abs(np.cos(sweep))) & (self.r > 1)
        ch[beam] = np.where(self.r[beam] > self.R * 0.55, '#', np.where(self.r[beam] > self.R * 0.2, '+', '.'))
        co[beam] = 6
        edge_glow = self.edge & (lag < 0.6)
        co[edge_glow] = 6; ch[edge_glow] = 'o'

        # blips
        a, r = self.blips(t)
        lag_b = np.mod(sweep - a, TAU)
        log = []
        for i in range(len(a)):
            x = int(round(self.cx + r[i] * np.cos(a[i])))
            y = int(round(self.cy + r[i] * np.sin(a[i]) / 2))
            fresh = np.exp(-lag_b[i] / 2.2)
            if fresh < 0.12:
                continue
            hostile = self.b_hostile[i]
            col = (9 if fresh > 0.5 else 8) if hostile else (11 if fresh > 0.6 else 10)
            put(ch, co, y, x - 1, '[' + ('x' if hostile else 'o') + ']', col)
            if fresh > 0.35:
                put(ch, co, y - 1, x + 2, self.b_tag[i], 8 if hostile else 2)
            log.append((lag_b[i], i, a[i], r[i]))

        put(ch, co, int(self.cy), int(self.cx), '+', 9)
        # bearing readout on the scope rim
        put(ch, co, 0, int(self.cx) - 2, '000', 2)
        put(ch, co, rows - 1, int(self.cx) - 2, '180', 2)
        put(ch, co, int(self.cy), int(self.cx + self.R + 3), '090', 2)

        # right panel: contact log
        px = int(self.cx + self.R + 9)
        if px < cols - 20:
            put(ch, co, 1, px, 'NETWATCH // SECTOR WATSON-07', 9)
            put(ch, co, 2, px, '-' * min(46, cols - px - 1), 7)
            put(ch, co, 3, px, 'BRG  %05.1f   SWEEP %4.2fHZ' % (np.degrees(sweep), self.speed / TAU), 5)
            put(ch, co, 4, px, 'MODE PASSIVE // ICE ARMED', 4)
            put(ch, co, 6, px, 'ID    TAG        BRG   RNG   STAT', 3)
            log.sort()
            for k, (_, i, ai, ri) in enumerate(log[:9]):
                hostile = self.b_hostile[i]
                stat = 'HOSTILE' if hostile else 'TRACK'
                if hostile and int(t * 3) % 2:
                    stat = '!' + stat
                line = '%s  %-9s  %03d  %4.1fk  %s' % (self.b_id[i], self.b_tag[i], int(np.degrees(ai)) % 360,
                                                    ri / self.R * 9.9, stat)
                put(ch, co, 7 + k, px, line, 8 if hostile else (5 if k else 6))
            nh = sum(self.b_hostile[i] for _, i, _, _ in log)
            y0 = rows - 9
            put(ch, co, y0, px, 'THREAT', 3)
            bar = int(min(1, nh / 4 + 0.12 * np.sin(t * 2) ** 2) * 30)
            put(ch, co, y0, px + 8, '|' * bar + '.' * (30 - bar), 0)
            co[y0, px + 8:px + 8 + bar] = 9
            co[y0, px + 8 + bar:px + 38] = 1
            put(ch, co, y0, px + 40, '%3d%%' % (bar * 100 // 30), 8)
            # intercept feed
            ev = int(t / 1.7)
            for k in range(4):
                e = ev - k
                if e < 0:
                    break
                i = (e * 5) % len(self.b_tag)
                msg = ['ping', 'trace', 'handshake', 'ICE probe', 'spoofed id', 'packet loss'][(e * 7) % 6]
                line = '> 21:%02d:%02d  %-9s %s' % ((e // 60 + 4) % 60, e % 60, self.b_tag[i], msg)
                put(ch, co, y0 - 6 + k, px, line, (8 if self.b_hostile[i] else 5) if k == 0 else 1)
            put(ch, co, y0 + 2, px, 'SIG ', 3)
            # tiny signal strip: scrolling bars
            xs = np.arange(40)
            h = (np.abs(np.sin(xs * 0.6 + t * 4) + 0.6 * np.sin(xs * 1.7 - t * 2.3)) * 2.2).astype(int)
            put(ch, co, y0 + 2, px + 4, ''.join(' ▁▂▃▄▅▆▇'[min(7, v)] for v in h), 5)
            put(ch, co, rows - 3, px, 'PING %04d  LAT %3dms  PKT %06X' % (int(t * self.speed / TAU) + 1,
                                                                        30 + int(9 * np.sin(t)), int(t * 731) & 0xFFFFFF), 2)
            put(ch, co, rows - 2, px, '> listening on 0.0.0.0:2077 _'[:29 + (int(t * 2) % 2)], 4)
        return ch, co

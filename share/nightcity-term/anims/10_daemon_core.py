"""DAEMON_CORE - donut.c-style lit ASCII torus (the daemon's core) with hazard-striped
red segments, an orbiting ring of glyph data that passes in front of / behind it
(shared z-buffer), and a quickhack upload queue with RAM cells."""
import numpy as np

TAU = 2 * np.pi
RAMP = np.array(list('.,-~:;=!*#$@'))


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


QUEUE = [('PING', 2.0), ('SHORT CIRCUIT', 4.0), ('SYSTEM RESET', 6.0), ('SYNAPSE BURNOUT', 5.0),
         ('CRIPPLE MOVEMENT', 3.0), ('OVERHEAT', 4.0), ('CONTAGION', 5.0)]


class Anim:
    name = 'DAEMON_CORE'
    file = 'qh.daemon'
    fps = 15

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.cx = min(cols * 0.25, 33)
        self.cy = (rows - 1) / 2
        th = np.linspace(0, TAU, 64, endpoint=False)          # around the tube
        ph = np.linspace(0, TAU, 200, endpoint=False)         # around the ring
        TH, PH = np.meshgrid(th, ph)
        self.TH, self.PH = TH.ravel(), PH.ravel()
        r1, r2 = 1.0, 2.1
        ct, st = np.cos(self.TH), np.sin(self.TH)
        cp, sp = np.cos(self.PH), np.sin(self.PH)
        circ = r2 + r1 * ct
        self.P = np.stack([circ * cp, r1 * st, -circ * sp], 1)        # torus in xz-plane ring, y up
        self.N = np.stack([ct * cp, st, -ct * sp], 1)
        band = np.floor(self.PH / TAU * 24).astype(int)
        self.red = (band % 6 == 0) | (band % 6 == 1)
        # orbiting glyph ring
        txt = 'DAEMON::SHORT_CIRCUIT//0xDEAD::ICEBREAKER//'
        n = 132
        self.ring_ch = np.array([txt[i % len(txt)] for i in range(n)])
        a = np.linspace(0, TAU, n, endpoint=False)
        self.ring_a = a
        self.light = np.array([-0.45, 0.6, -0.65])
        self.light /= np.linalg.norm(self.light)
        self.K2 = 14.0
        self.scale = min(rows / 2 - 1, cols / 8) * (self.K2 - 3.1) / (3.1 * self.K2)   # rows per unit

    def project(self, P):
        z = P[:, 2] + self.K2
        ooz = 1.0 / z
        k = self.K2 * self.scale
        col = np.rint(self.cx + 2 * k * P[:, 0] * ooz).astype(int)
        row = np.rint(self.cy - k * P[:, 1] * ooz).astype(int)
        return row, col, ooz

    def frame(self, t):
        rows, cols = self.rows, self.cols
        ch = np.full((rows, cols), ' ', dtype='<U1')
        co = np.zeros((rows, cols), np.int16)
        A, B = t * 0.55, t * 0.31
        ca, sa, cb, sb = np.cos(A), np.sin(A), np.cos(B), np.sin(B)
        Rx = np.array([[1, 0, 0], [0, ca, -sa], [0, sa, ca]])
        Rz = np.array([[cb, -sb, 0], [sb, cb, 0], [0, 0, 1]])
        M = Rz @ Rx
        P = self.P @ M.T
        N = self.N @ M.T
        L = N @ self.light
        row, col, ooz = self.project(P)
        # glyph ring (tilted orbit, independent spin)
        ra = self.ring_a + t * 0.8
        tilt = 0.45
        rr = 3.75
        RP = np.stack([rr * np.cos(ra), rr * np.sin(ra) * np.sin(tilt) * 0.6, rr * np.sin(ra) * np.cos(tilt)], 1)
        rrow, rcol, rooz = self.project(RP)
        # combined z-buffer: nearest (largest ooz) wins per cell
        allr = np.concatenate([row, rrow])
        allc = np.concatenate([col, rcol])
        allz = np.concatenate([ooz, rooz + 0.002])
        ok = (allr >= 0) & (allr < rows) & (allc >= 0) & (allc < cols)
        idx = np.where(ok, allr * cols + allc, -1)
        order = np.lexsort((-allz, idx))
        ids = idx[order]
        first = np.r_[True, ids[1:] != ids[:-1]] & (ids >= 0)
        win = order[first]
        flat_ch = ch.ravel()
        flat_co = co.ravel()
        nT = len(row)
        tor = win[win < nT]
        rng_ = win[win >= nT] - nT
        lum = L[tor]
        li = np.clip(((lum + 0.15) / 1.15 * 11.9).astype(int), 0, 11)
        flat_ch[idx[tor]] = RAMP[li]
        red = self.red[tor]
        c_teal = np.where(lum > 0.93, 11, np.where(lum > 0.55, 6, np.where(lum > 0.15, 5, 4)))
        c_red = np.where(lum > 0.6, 9, np.where(lum > 0.15, 8, 7))
        flat_co[idx[tor]] = np.where(red, c_red, c_teal)
        # ring glyphs: front half bright red, back half dim
        front = RP[rng_, 2]
        flat_ch[idx[rng_ + nT]] = self.ring_ch[rng_]
        flat_co[idx[rng_ + nT]] = np.where(front < -1.5, 9, np.where(front < 1.5, 8, 1))

        # --- right panel ---------------------------------------------------------
        px = int(self.cx * 2 + 4)
        if px < cols - 30:
            put(ch, co, 1, px, 'DAEMON QUEUE // CYBERDECK MK.5', 9)
            put(ch, co, 2, px, '-' * min(46, cols - px - 1), 7)
            total = sum(d for _, d in QUEUE)
            tt = t % (total + 3)
            acc = 0.0
            for i, (nm, dur) in enumerate(QUEUE):
                y = 4 + i * 2
                p = np.clip((tt - acc) / dur, 0, 1)
                acc += dur
                bar = int(p * 20)
                state = 'DONE' if p >= 1 else ('UPLD' if p > 0 else 'WAIT')
                colname = 6 if p >= 1 else (11 if p > 0 else 2)
                put(ch, co, y, px, '%02d %-17s' % (i + 1, nm), colname)
                put(ch, co, y, px + 21, '[', 2)
                put(ch, co, y, px + 22, '#' * bar, 8 if p < 1 else 5)
                put(ch, co, y, px + 22 + bar, '.' * (20 - bar), 1)
                put(ch, co, y, px + 42, ']', 2)
                put(ch, co, y, px + 44, state, 9 if state == 'UPLD' and int(t * 4) % 2 else colname)
            y = 4 + len(QUEUE) * 2 + 1
            ram = 12
            used = int(3 + 9 * (tt / (total + 3)))
            put(ch, co, y, px, 'RAM', 3)
            for k in range(ram):
                put(ch, co, y, px + 5 + k * 2, '■' if k < used else '□', 9 if k < used else 1)
            put(ch, co, y, px + 30, '%2d/%2d' % (used, ram), 8)
            put(ch, co, rows - 2, px, 'TARGET: ARASAKA.SUBNET-7 // TRACE %3d%%' % min(99, int(tt * 3)), 5)
            put(ch, co, rows - 1, px, '> daemon.inject(core) _'[:22 + int(t * 2) % 2], 4)
        return ch, co

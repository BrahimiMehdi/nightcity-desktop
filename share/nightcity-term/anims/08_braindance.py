"""BRAINDANCE - BD editor scrubbing a recording: braille-resolution EEG trace (visual layer),
mirrored audio envelope, scrolling thermal strip, clue markers and a fixed playhead.
Left of the playhead = analysed (lit), right = unscanned (dim)."""
import numpy as np

BR = np.array([chr(0x2800 + i) for i in range(256)])
# braille dot bits for (sub-row 0..3, sub-col 0..1)
BITS = np.array([[0x01, 0x08], [0x02, 0x10], [0x04, 0x20], [0x40, 0x80]])
HEAT = np.array(list(' .:░▒▓█'))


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


def pack(mask):
    """bool (4h, 2w) -> braille chars (h, w); also returns which cells are non-empty"""
    h4, w2 = mask.shape
    m = mask.reshape(h4 // 4, 4, w2 // 2, 2)
    code = (m * BITS[None, :, None, :]).sum(axis=(1, 3))
    return BR[code], code > 0


class Anim:
    name = 'BRAINDANCE'
    file = 'bd.rec'
    fps = 15

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.lx = 9                                   # label gutter
        self.w = cols - self.lx - 1
        self.ph = int(self.lx + self.w * 0.64)        # playhead column
        # vertical layout scaled to rows
        r = rows
        self.vis = (3, max(5, int(r * 0.33)))        # (top row, height)
        self.aud = (self.vis[0] + self.vis[1] + 1, max(4, int(r * 0.27)))
        self.thm = (self.aud[0] + self.aud[1] + 1, max(3, int(r * 0.18)))
        self.rul = self.thm[0] + self.thm[1] + 1
        self.sub_x = np.arange(self.w * 2, dtype=float)
        self.rate = 9.0                               # sub-columns per second of recording
        rng = np.random.default_rng(42)
        self.clues = np.sort(rng.uniform(0, 600, 40))
        self.clue_kind = rng.integers(0, 3, 40)

    def eeg(self, u):
        base = (0.45 * np.sin(u * 0.9) + 0.25 * np.sin(u * 2.3 + 1) + 0.12 * np.sin(u * 5.1)
                + 0.08 * np.sin(u * 11.7 + np.sin(u * 0.3) * 3))
        # QRS-like spikes every ~3.2 s of recording
        k = np.mod(u, 3.2 * 9) - 13
        spike = 1.6 * np.exp(-(k / 0.9) ** 2) - 0.7 * np.exp(-((k - 2.2) / 1.2) ** 2)
        return base * (0.7 + 0.3 * np.sin(u * 0.05)) + spike

    def frame(self, t):
        rows, cols = self.rows, self.cols
        ch = np.full((rows, cols), ' ', dtype='<U1')
        co = np.zeros((rows, cols), np.int16)
        lx, w, ph = self.lx, self.w, self.ph
        scroll = t * self.rate
        u = self.sub_x + scroll                       # recording position per sub-column
        past = np.arange(w) + lx < ph

        # --- VISUAL: EEG trace -------------------------------------------------
        top, h = self.vis
        y = self.eeg(u / 1.0)
        ys = (h * 4 - 1) * (0.5 - y * 0.27)
        ys = np.clip(ys, 0, h * 4 - 1)
        lo = np.minimum(ys, np.roll(ys, 1))
        hi = np.maximum(ys, np.roll(ys, 1))
        lo[0] = hi[0] = ys[0]
        Y = np.arange(h * 4)[:, None]
        mask = (Y >= np.floor(lo)) & (Y <= np.ceil(hi))
        # faint baseline every other sub-col
        base = (Y == (h * 4) // 2) & (np.arange(w * 2) % 6 == 0)
        bc, bon = pack(base & ~mask)
        lc, lon = pack(mask)
        blk = (slice(top, top + h), slice(lx, lx + w))
        ch[blk] = np.where(lon, lc, np.where(bon, bc, ' '))
        co[blk] = np.where(lon, np.where(past, 6, 2), np.where(bon, 1, 0))

        # --- AUDIO: mirrored envelope -----------------------------------------
        top, h = self.aud
        a = (np.abs(np.sin(u * 0.21) * np.sin(u * 0.047 + 1)) * 0.75
             + 0.25 * np.abs(np.sin(u * 1.7) * np.sin(u * 0.63)))
        a *= 0.55 + 0.45 * (np.sin(u * 3.9) > -0.3)
        amp = a * (h * 2 - 0.5)
        Y = np.arange(h * 4)[:, None] - (h * 2 - 0.5)
        env = np.abs(Y) <= amp
        lc, lon = pack(env & (np.arange(w * 2) % 2 == 0))   # thin vertical bars
        blk = (slice(top, top + h), slice(lx, lx + w))
        ch[blk] = np.where(lon, lc, ' ')
        loud = (a.reshape(w, 2).max(1) > 0.6)
        co[blk] = np.where(lon, np.where(past, np.where(loud, 9, 8), 1), 0)
        mid = top + h // 2
        m = ~lon[h // 2]
        ch[mid, lx:lx + w][m & (np.arange(w) % 2 == 0)] = '-'
        co[mid, lx:lx + w][m & (np.arange(w) % 2 == 0)] = 7

        # --- THERMAL: scrolling heat strip -------------------------------------
        top, h = self.thm
        uc = u[::2]
        rr = np.arange(h)[:, None]
        heat = (0.5 + 0.35 * np.sin(uc * 0.08 + rr * 0.9) * np.cos(uc * 0.031 - rr * 0.4)
                + 0.25 * np.exp(-((np.mod(uc, 70) - 35) / 6) ** 2))
        lvl = np.clip((heat * 6.2).astype(int), 0, 6)
        blk = (slice(top, top + h), slice(lx, lx + w))
        ch[blk] = HEAT[lvl]
        hc = np.where(lvl >= 6, 9, np.where(lvl >= 4, 8, np.where(lvl >= 2, 7, 1)))
        co[blk] = np.where(lvl > 0, np.where(past[None, :], hc, 1), 0)

        # --- ruler + clue markers ---------------------------------------------
        r = self.rul
        colpos = (np.arange(w) * 2 + scroll) / self.rate     # seconds of recording at each col
        sec = np.floor(colpos).astype(int)
        tick = np.diff(np.concatenate([[sec[0] - 1], sec])) != 0
        ch[r, lx:lx + w] = np.where(tick, np.where(sec % 5 == 0, '|', "'"), '.')
        co[r, lx:lx + w] = np.where(tick & (sec % 5 == 0), 3, 1)
        for i in np.nonzero(tick & (sec % 10 == 0))[0]:
            if -6 < lx + i - ph < 12:
                continue
            put(ch, co, r + 1, lx + i, '%02d:%02d' % (sec[i] // 60, sec[i] % 60), 2)
        span0, span1 = colpos[0], colpos[-1]
        cl = self.clues
        cpos = []
        for c, k in zip(cl, self.clue_kind):          # 40 items, cheap
            cc = c % 120
            for rep in (np.floor(span0 / 120) * 120 + cc, np.floor(span0 / 120) * 120 + cc + 120):
                if span0 <= rep <= span1:
                    x = lx + int((rep * self.rate - scroll) / 2)
                    cpos.append((x, k))
        for x, k in cpos:
            col = (13, 6, 9)[k] if x < ph else 1
            put(ch, co, self.vis[0] - 1, x, ('v', 'v', 'v')[k], col)
            for rr_ in range(self.vis[0], self.thm[0] + self.thm[1]):
                if ch[rr_, x] == ' ':
                    ch[rr_, x] = ':'
                    co[rr_, x] = 1

        # --- playhead --------------------------------------------------------------
        for rr_ in range(self.vis[0] - 1, self.rul + 1):
            ch[rr_, ph] = '│'
            co[rr_, ph] = 11
        put(ch, co, self.vis[0] - 2, ph - 1, '[|]', 11)
        tc = scroll / self.rate + self.w * 0.64 * 2 / self.rate
        put(ch, co, self.rul + 1, ph + 2, '%02d:%02d:%02d' % (int(tc) // 60, int(tc) % 60, int(tc * 24) % 24), 11)

        # --- labels + header ------------------------------------------------------
        layer = int(t / 3) % 3
        names = ['VISUAL', 'AUDIO', 'THERMAL']
        for i, (blkpos, nm, colA) in enumerate(((self.vis, 'VIS', 6), (self.aud, 'AUD', 9), (self.thm, 'THM', 8))):
            put(ch, co, blkpos[0], 0, nm, colA if i == layer else 2)
            put(ch, co, blkpos[0] + 1, 0, '%+5.2f' % [y[ph * 2 - 2 * lx], a[ph * 2 - 2 * lx], heat[0, ph - lx]][i], 1 if i != layer else 3)
            put(ch, co, blkpos[0] + blkpos[1] - 1, 0, '-' * 7, 1)
        put(ch, co, 0, 0, 'BD EDITOR', 9)
        put(ch, co, 0, 11, '// REC 0x3F9A  SUBJ: [REDACTED]  ', 2)
        x = 46
        for i, nm in enumerate(names):
            s = '[' + nm + ']'
            put(ch, co, 0, x, s, 6 if i == layer else 1)
            x += len(s) + 1
        nclue = sum(1 for xx, _ in cpos if xx < ph)
        put(ch, co, 0, cols - 26, 'CLUES %02d  SYNC %3d%%' % (nclue, 92 + int(4 * np.sin(t))), 13 if int(t * 2) % 2 else 12)
        put(ch, co, 1, 0, '-' * cols, 7)
        if self.rul + 3 < rows:
            keys = '[F] SCAN   [R] REWIND   [Space] PAUSE   [Tab] LAYER   [E] EXIT BRAINDANCE'
            put(ch, co, rows - 1, 0, keys, 1)
            put(ch, co, rows - 1, cols - 18, 'analysing' + '.' * (int(t * 3) % 4), 5)
        return ch, co

"""BREACH_PROTOCOL — Cyberpunk 2077's hacking minigame: hex rain behind a code matrix that
traces a row/column path into the buffer, then flashes DAEMON UPLOADED and starts a new grid."""
import numpy as np

HEX = ['1C', '55', 'BD', 'E9', '7A', 'FF']
N = 6                 # matrix size
CELL = 5              # columns per matrix cell
STEP = 0.75           # seconds per pick


class Anim:
    name = 'BREACH_PROTOCOL'
    file = 'ICE.v4'
    fps = 14

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.rng = np.random.default_rng()
        self.heads = self.rng.uniform(-rows, rows, cols)
        self.speed = self.rng.uniform(0.25, 0.7, cols)
        self.glyph = self.rng.choice(list('0123456789ABCDEF'), size=(rows, cols))
        self.last_t = 0.0
        self.round = -1
        # matrix placement (left-centre) and side panel
        self.mx = 10
        self.my = (rows - N) // 2
        self.px = self.mx + N * CELL + 10

    def new_round(self):
        self.grid = self.rng.integers(0, len(HEX), size=(N, N))
        # alternating row/column walk of 7 picks starting on row 0
        path, r, c, used = [], 0, int(self.rng.integers(0, N)), set()
        for k in range(7):
            if k % 2 == 0:      # pick along current row -> new column
                opts = [x for x in range(N) if (r, x) not in used]
                c = int(self.rng.choice(opts))
            else:               # pick along current column -> new row
                opts = [y for y in range(N) if (y, c) not in used]
                r = int(self.rng.choice(opts))
            used.add((r, c))
            path.append((r, c))
        self.path = path
        self.seq = [HEX[self.grid[r, c]] for r, c in path[2:5]]

    def warmup(self, t):
        self.frame(t)

    def frame(self, t):
        rows, cols = self.rows, self.cols
        dt = max(0.0, min(0.5, t - self.last_t))
        self.last_t = t
        chars = np.full((rows, cols), ' ', dtype='<U1')
        colors = np.zeros((rows, cols), dtype=np.int16)

        # --- hex rain (every other column)
        self.heads += self.speed * dt * 14
        reset = self.heads - 14 > rows
        self.heads[reset] = self.rng.uniform(-12, 0, reset.sum())
        if self.rng.random() < 0.5:
            rr, cc = self.rng.integers(0, rows), self.rng.integers(0, cols)
            self.glyph[rr, cc] = self.rng.choice(list('0123456789ABCDEF'))
        y = np.arange(rows)[:, None]
        dist = self.heads[None, :] - y              # 0 at head, grows up the trail
        on = (dist >= 0) & (dist < 12) & (np.arange(cols)[None, :] % 2 == 0)
        chars[on] = self.glyph[on]
        colors[on & (dist < 1)] = 11
        colors[on & (dist >= 1) & (dist < 4)] = 5
        colors[on & (dist >= 4)] = 4

        # --- round timing
        rnd = int(t // (STEP * 10))
        if rnd != self.round:
            self.round = rnd
            self.new_round()
        local = t - rnd * STEP * 10
        picks = min(len(self.path), int(local / STEP))
        done = picks >= len(self.path)

        # clear panel areas
        mx, my = self.mx, self.my
        bx0, bx1 = mx - 3, mx + N * CELL + 1
        by0, by1 = my - 3, my + N + 3
        chars[max(0, by0):by1, max(0, bx0):bx1] = ' '
        colors[max(0, by0):by1, max(0, bx0):bx1] = 0
        px = self.px
        chars[max(0, by0):by1, px - 2:min(cols, px + 40)] = ' '
        colors[max(0, by0):by1, px - 2:min(cols, px + 40)] = 0

        def put(r, c, s, col):
            if 0 <= r < rows:
                for i, ch in enumerate(s):
                    if 0 <= c + i < cols:
                        chars[r, c + i] = ch
                        colors[r, c + i] = col

        put(my - 2, mx - 1, 'CODE MATRIX', 9)
        cur = self.path[min(picks, len(self.path) - 1)]
        for r in range(N):
            for c in range(N):
                h = HEX[self.grid[r, c]]
                k = next((i for i, p in enumerate(self.path) if p == (r, c)), None)
                col = 5
                if k is not None and k < picks:
                    col = 9
                    h = '[]' if (t * 4) % 2 < 1 and k == picks - 1 else h
                active = (picks % 2 == 0 and r == cur[0]) or (picks % 2 == 1 and c == cur[1])
                if not done and active and col != 9:
                    col = 6
                put(my + r, mx + c * CELL, h, col)

        buf = ' '.join(HEX[self.grid[r, c]] for r, c in self.path[:picks])
        cursor = '_' if (t * 3) % 2 < 1 else ' '
        put(my + N + 1, mx - 1, 'BUFFER> ' + buf + cursor, 11)

        put(my - 2, px, 'SEQUENCE REQUIRED TO UPLOAD', 9)
        for i, s in enumerate(self.seq):
            hit = picks >= 5 or (picks > 2 + i)
            put(my, px + i * 4, s, 9 if hit else 3)
        put(my + 2, px, 'DAEMONS', 3)
        for i, d in enumerate(['ICEPICK', 'MASS VULNERABILITY', 'DATAMINE_V3']):
            put(my + 3 + i, px, ('[x] ' if done else '[ ] ') + d, 6 if done else 2)
        if done:
            if (t * 5) % 2 < 1.3:
                put(my + N + 1, px, '>> DAEMON UPLOADED // ACCESS GRANTED', 9)
        else:
            left = STEP * 10 - local
            put(my + N + 1, px, 'BREACH TIME  %05.2f' % left, 12)
        return chars, colors

    def overlay(self, cr, w, h, t, cw, ch):
        mx, my = self.mx, self.my
        # matrix frame
        x0, y0 = (mx - 2) * cw, (my - 1) * ch - 6
        x1, y1 = (mx + N * CELL) * cw, (my + N + 2) * ch + 2
        cr.set_source_rgba(1.0, 0.165, 0.302, 0.85)
        cr.set_line_width(1.5)
        cr.rectangle(x0, y0, x1 - x0, y1 - y0)
        cr.stroke()
        # highlighted row/column band
        rnd = int(t // (STEP * 10))
        local = t - rnd * STEP * 10
        picks = min(len(self.path), int(local / STEP))
        if picks < len(self.path):
            r, c = self.path[min(picks, len(self.path) - 1)] if picks == 0 else self.path[picks - 1]
            cr.set_source_rgba(0.176, 0.886, 0.902, 0.10)
            if picks % 2 == 0:
                cr.rectangle(x0 + 2, (my + r) * ch - 1, x1 - x0 - 4, ch)
            else:
                cr.rectangle((mx + c * CELL) * cw - 4, my * ch - 1, 2 * cw + 8, N * ch)
            cr.fill()
        # side panel frame (cut corner)
        px = self.px
        sx0, sy0, sx1, sy1 = (px - 1) * cw, (my - 1) * ch - 6, (px + 39) * cw, (my + N + 2) * ch + 2
        cr.set_source_rgba(0.176, 0.886, 0.902, 0.45)
        cr.set_line_width(1)
        cr.move_to(sx0 + 10, sy0); cr.line_to(sx1, sy0); cr.line_to(sx1, sy1 - 10)
        cr.line_to(sx1 - 10, sy1); cr.line_to(sx0, sy1); cr.line_to(sx0, sy0 + 10); cr.close_path()
        cr.stroke()

"""BLACKWALL - a living red firewall of mutating glyph-bricks. Horizontal tears rip through
it with chromatic split, a teal fracture creeps open in the middle and leaks data shards,
and the warning plate glitches."""
import numpy as np

GLY = np.array(list('01#$%&*+=<>/\\|!?:;{}[]^~'))
SHADE = np.array(list(' .:+*#'))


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


def hash2(a, b, c=0):
    h = (a * 374761393 + b * 668265263 + c * 2147483647) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return (h ^ (h >> 16)) & 0xFFFF


class Anim:
    name = 'BLACKWALL'
    file = 'wall.dmp'
    fps = 14

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        yy, xx = np.mgrid[0:rows, 0:cols]
        self.yy, self.xx = yy, xx
        self.fy, self.fx = yy.astype(float), xx.astype(float)
        # brick layout: 4-row courses, 12-col bricks, staggered
        course = yy // 4
        off = (course % 2) * 6
        self.mortar_h = (yy % 4) == 0
        self.mortar_v = ((xx + off) % 12) == 0
        self.brick_id = course * 64 + (xx + off) // 12
        rng = np.random.default_rng(1337)
        self.brick_heat = rng.random(self.brick_id.max() + 1)
        self.cell_rand = rng.integers(0, 1 << 16, (rows, cols))
        # fracture: jagged random walk from top to bottom with two branches
        cx = cols * 0.5
        path = []
        x = cx
        glyph = []
        px_prev = int(x)
        for y in range(rows):
            x += rng.choice([-2, -1, 0, 1, 2], p=[0.15, 0.25, 0.2, 0.25, 0.15])
            x = int(np.clip(x, cx - 10, cx + 10))
            dx = x - px_prev
            lo, hi = sorted((px_prev, x))
            for xi in range(lo, hi + 1):      # connected: fill horizontal run
                path.append((y, xi))
                glyph.append('|' if dx == 0 else ('\\' if dx > 0 else '/') if xi == x else '_')
            px_prev = x
        main = len(path)
        for start, dirn in ((10, -1), (22, 1)):
            y, x = path[[i for i, p in enumerate(path) if p[0] == start][0]]
            for k in range(16):
                dy = rng.choice([-1, 0, 0, 1])
                x += dirn * rng.integers(1, 3)
                y += dy
                if 0 <= y < rows and 0 <= x < cols:
                    path.append((int(y), int(x)))
                    glyph.append('_' if dy == 0 else ('\\' if (dy > 0) == (dirn > 0) else '/'))
        self.crack = np.array(path)
        self.crack_g = np.array(glyph)
        self.main = main
        self.crack_len = len(path)
        self.crack_d = np.full((rows, cols), 99.0)
        for (py, px) in path:                 # init only: distance field to crack
            d = np.hypot((xx - px) / 2.0, (yy - py))
            np.minimum(self.crack_d, d, out=self.crack_d)
        # shards
        n = 46
        self.sh_y0 = rng.choice(self.crack[:main, 0], n).astype(float)
        self.sh_vx = rng.uniform(-14, 14, n)
        self.sh_vy = rng.uniform(-2.5, 2.5, n)
        self.sh_ph = rng.uniform(0, 4, n)
        self.sh_ch = rng.choice(list('01<>/\\#%'), n)
        self.sh_x0 = np.interp(self.sh_y0, self.crack[:main, 0], self.crack[:main, 1])

    def frame(self, t):
        rows, cols = self.rows, self.cols
        fx, fy = self.fx, self.fy
        step = int(t * self.fps)
        # flowing intensity field (wall "breathes" and crawls upward)
        I = (np.sin(fx * 0.11 + t * 0.7) * np.cos(fy * 0.35 + t * 0.9 + fx * 0.03)
             + 0.6 * np.sin(fx * 0.045 - fy * 0.21 - t * 1.3)
             + 0.4 * np.sin((fx + fy * 2) * 0.09 + t * 0.4))
        I = I / 2.0 + self.brick_heat[self.brick_id] * 0.55 - 0.1
        mut = (self.cell_rand + step * 7919 * (self.cell_rand % 3 == 0)) % len(GLY)
        ch = GLY[mut]
        co = np.zeros((rows, cols), np.int16)
        show = I > 0.45
        co[show] = 7
        co[I > 0.72] = 8
        co[I > 0.95] = 9
        ch = np.where(show, ch, ' ')
        # mortar grid in dim red
        live = I > 0.2
        mh, mv = self.mortar_h & live, self.mortar_v & ~self.mortar_h & live
        ch[mh] = '-'
        co[mh] = 7
        ch[mv] = '|'
        co[mv] = 7
        ch[mh & self.mortar_v] = '+'

        # fracture opens and heals on a 9 s cycle
        cyc = (t % 9.0) / 9.0
        open_ = np.clip(np.sin(np.pi * cyc) * 1.6, 0, 1)
        glow = self.crack_d < 0.9 + 2.0 * open_
        core = self.crack_d < 0.6
        flick = (hash2(step, 3) % 5) != 0
        if open_ > 0.05:
            ch = np.where(glow & ~core, np.where(co > 0, ch, '.'), ch)
            gm = glow & ~core
            co[gm] = np.where(self.crack_d[gm] < 1.2 * open_ + 0.6, 5, 4)
            ch[gm & (co == 5) & (ch == ' ')] = ':'
            n_on = int(self.crack_len * min(1, open_ * 1.3))
            seg = self.crack[:n_on]
            ch[seg[:, 0], seg[:, 1]] = self.crack_g[:n_on]
            co[seg[:, 0], seg[:, 1]] = 6 if flick else 11
            # gutter of darkness right around the core: wall burns away
            burn = (self.crack_d < 2.2 * open_) & ~core & (self.crack_d > 1.0)
            ch[burn & (hash2(step // 2, 1) % 2 == 0)] = ' '
            # shards streaming out of the crack
            age = (t * 0.9 + self.sh_ph) % 4.0
            alive = age < 3.0 * open_ + 0.1
            sx = np.rint(self.sh_x0 + self.sh_vx * age).astype(int)
            sy = np.rint(self.sh_y0 + self.sh_vy * age).astype(int)
            ok = alive & (sx >= 0) & (sx < cols) & (sy >= 0) & (sy < rows)
            ch[sy[ok], sx[ok]] = self.sh_ch[ok]
            co[sy[ok], sx[ok]] = np.where(age[ok] < 0.8, 11, np.where(age[ok] < 1.8, 6, 5))

        # horizontal tears with chromatic split (re-rolled ~6x per second)
        tseed = int(t * 6)
        for k in range(3):
            h = hash2(tseed, k, 11)
            if h % 3 == 0:
                continue
            r0 = h % rows
            hgt = 1 + (h >> 4) % 3
            shift = ((h >> 7) % 25) - 12
            r1 = min(rows, r0 + hgt)
            ch[r0:r1] = np.roll(ch[r0:r1], shift, axis=1)
            co[r0:r1] = np.roll(co[r0:r1], shift, axis=1)
            band = co[r0:r1]
            band[band > 0] = 8
            # teal ghost one row below, offset the other way
            g = r1
            if g < rows:
                gm = np.roll(co[r0] > 0, -shift // 2)
                co[g][gm & (co[g] == 0)] = 4
                ch[g][gm & (ch[g] == ' ')] = '_'
            # bright leading fragments
            x0 = (h >> 3) % (cols - 12)
            ch[r0, x0:x0 + 6 + h % 6] = list('█▓▒░░░░░░░░░')[:6 + h % 6]
            co[r0, x0:x0 + 6 + h % 6] = 9

        # warning plate
        msg1 = ' BLACKWALL // NETWATCH PERIMETER '
        msg2 = ' ROGUE AI ACTIVITY BEYOND THIS POINT '
        msg3 = ' DO NOT CROSS '
        w = len(msg2) + 4
        x0, y0 = cols // 2 - w // 2, rows // 2 - 3
        ch[y0:y0 + 7, x0:x0 + w] = ' '
        co[y0:y0 + 7, x0:x0 + w] = 0
        put(ch, co, y0, x0, '+' + '-' * (w - 2) + '+', 8)
        put(ch, co, y0 + 6, x0, '+' + '-' * (w - 2) + '+', 8)
        for r in range(y0 + 1, y0 + 6):
            put(ch, co, r, x0, '|', 8)
            put(ch, co, r, x0 + w - 1, '|', 8)
        for r, m, col in ((y0 + 1, msg1, 9), (y0 + 3, msg2, 10), (y0 + 5, msg3, 9)):
            mm = list(m)
            for i in range(len(mm)):          # ~40 chars: per-character corruption
                hv = hash2(step // 2, i, r)
                if hv % 23 == 0:
                    mm[i] = GLY[hv % len(GLY)]
            put(ch, co, r, cols // 2 - len(m) // 2, ''.join(mm), col)
        if open_ > 0.5 and int(t * 4) % 2:
            put(ch, co, y0 + 4, cols // 2 - 13, '!! INTEGRITY BREACH %02d%% !!' % int(open_ * 99), 13)
        else:
            put(ch, co, y0 + 4, cols // 2 - 13, '   integrity  %3d%%  ok    ' % int(100 - open_ * 40), 2)
        return ch, co

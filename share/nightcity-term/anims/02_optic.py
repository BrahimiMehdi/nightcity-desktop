"""KIROSHI_OPTICS — ASCII eye: rotating iris streaks, breathing pupil, blinks, crosshair and a
scan line sweeping down, with target readouts. Inspired by the CRT-eye / ASCII-eye pins."""
import numpy as np

RAMP = np.array(list(' .,:;-=+*#%@'))
STREAK = np.array(list('-\\|/'))


class Anim:
    name = 'KIROSHI_OPTICS'
    file = 'scan.exe'
    fps = 14

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        # physical coords: cells are 7x14 px -> x scaled by 0.5 relative to y
        x = (np.arange(cols) - cols / 2 + 0.5) * 7
        y = (np.arange(rows) - rows / 2 + 0.5) * 14
        s = rows * 14 / 2 * 0.92
        self.u, self.v = np.meshgrid(x / s, y / s)
        self.r = np.hypot(self.u, self.v)
        self.ang = np.arctan2(self.v, self.u)
        self.rng = np.random.default_rng()
        self.targets = ['TARGET  : ANALYZING', 'THREAT  : LOW', 'AFFIL.  : UNKNOWN', 'BOUNTY  : 0 ED']

    def frame(self, t):
        u, v, r, ang = self.u, self.v, self.r, self.ang
        chars = np.full(u.shape, ' ', dtype='<U1')
        colors = np.zeros(u.shape, dtype=np.int16)

        ph = t % 7.0
        open_ = abs(np.cos(ph / 0.3 * np.pi)) if ph < 0.3 else 1.0
        lid = np.clip(1 - (np.abs(u) / 1.7) ** 2, 0, None) * 0.86 * open_
        inside = (np.abs(v) < lid) & (np.abs(u) < 1.7)
        iris_r, pupil = 0.66, 0.20 + 0.06 * np.sin(t * 0.7)

        # sclera texture
        n = np.sin(u * 9 + t) * np.sin(v * 13 - t * 0.7)
        scl = inside & (r >= iris_r)
        chars[scl & (n > 0.3)] = ':'
        chars[scl & (n <= 0.3) & (n > -0.25)] = '.'
        colors[scl] = 2

        # iris: rotating radial streaks
        iris = inside & (r < iris_r) & (r >= pupil)
        k = (np.sin(ang * 22 + t * 1.3) * 0.5 + 0.5) * (1 - (r - pupil) / (iris_r - pupil) * 0.55)
        sidx = (np.floor((ang + np.pi) / (np.pi / 4) + t * 1.5).astype(int)) % 4
        ch = np.where(k > 0.45, STREAK[sidx], RAMP[np.clip((3 + k * 9).astype(int), 0, 11)])
        chars[iris] = ch[iris]
        colors[iris & (r < 0.42)] = 9
        colors[iris & (r >= 0.42)] = 6
        colors[iris & (k < 0.3)] = np.where(r[iris & (k < 0.3)] < 0.42, 8, 5)
        ring = inside & (np.abs(r - iris_r) < 0.035)
        chars[ring] = 'o'
        colors[ring] = 9
        pr = inside & (np.abs(r - pupil) < 0.03)
        chars[pr] = '.'
        colors[pr] = 11
        # specular glint
        glint = (np.hypot(u + 0.18, v + 0.2) < 0.06) & inside
        chars[glint] = '@'
        colors[glint] = 11

        # lids
        edge = (np.abs(np.abs(v) - lid) < 0.05) & (np.abs(u) < 1.7) & (lid > 0.02)
        chars[edge] = '='
        colors[edge] = 9

        # stray data outside
        out = ~inside & ~edge
        noise = self.rng.random(u.shape) < 0.006
        chars[out & noise] = self.rng.choice(['0', '1'], size=int((out & noise).sum()))
        colors[out & noise] = 1

        # crosshair + corner brackets
        cx = np.abs(u) < 0.012
        ch_v = cx & (np.abs(v) > 0.8)
        chars[ch_v] = '|'
        colors[ch_v] = 9
        ch_h = (np.abs(v) < 0.03) & (np.abs(u) > 1.78) & (np.abs(u) < 2.2)
        chars[ch_h] = '-'
        colors[ch_h] = 9

        # scan line
        scan = ((t * 0.32) % 1.4 - 0.2) * 2 - 1
        sl = (np.abs(v - scan) < 0.04) & (chars != ' ')
        colors[sl] = 11

        # readouts
        rows, cols = self.rows, self.cols

        def put(rr, c, s, col):
            for i, chh in enumerate(s):
                if 0 <= c + i < cols and 0 <= rr < rows:
                    chars[rr, c + i] = chh
                    colors[rr, c + i] = col

        put(1, 2, 'KIROSHI OPTICS MK.4', 9)
        put(2, 2, 'ZOOM x%.1f' % (2 + np.sin(t * 0.3)), 5)
        lock = min(99, int(t * 23) % 140)
        put(rows - 3, 2, 'TGT LOCK %3d%%' % min(lock, 99), 9 if lock >= 99 else 12)
        put(rows - 2, 2, '[ HOSTILE: NONE ]  [ ID: V // MERC ]', 8)
        shown = int(t * 1.2) % (len(self.targets) + 2)
        for i, s in enumerate(self.targets[:shown]):
            put(1 + i, cols - 24, s, 6 if i == 0 else 5)
        return chars, colors

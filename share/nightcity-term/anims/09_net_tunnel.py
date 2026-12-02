"""NET_TUNNEL - demoscene tunnel fly-through: diving down a data conduit into the Net.
Ring and rail glyphs follow the tunnel's local orientation, depth fog darkens the
vanishing point, packets race along the rails towards the viewer."""
import numpy as np

TAU = 2 * np.pi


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


def orient(a):
    """screen angle -> line glyph for a line running in that direction"""
    k = np.mod(np.rint(a / (np.pi / 4)).astype(int), 4)
    # 0: horizontal, 1: down-right diag (y down), 2: vertical, 3: down-left diag
    return np.array(['-', '\\', '|', '/'])[k]


class Anim:
    name = 'NET_TUNNEL'
    file = 'warp.exe'
    fps = 18

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        yy, xx = np.mgrid[0:rows, 0:cols].astype(float)
        self.xx, self.yy = xx, yy
        self.nrail = 16
        self.speed = 2.2

    def frame(self, t):
        rows, cols = self.rows, self.cols
        ch = np.full((rows, cols), ' ', dtype='<U1')
        co = np.zeros((rows, cols), np.int16)
        # wandering vanishing point; the tunnel bends towards it
        cx = cols / 2 + cols * 0.17 * np.sin(t * 0.37)
        cy = rows / 2 + rows * 0.16 * np.sin(t * 0.29 + 1)
        dx = self.xx - cx
        dy = (self.yy - cy) * 2.0
        d = np.hypot(dx, dy) + 1e-6
        a = np.arctan2(dy, dx)
        twist = t * 0.25
        z = 28.0 / d                                   # depth
        v = z + t * self.speed                         # along-tunnel texture coord
        u = (a + twist + 0.15 * z) / TAU * self.nrail  # around-tunnel coord (slight spiral)
        fv = np.mod(v, 1.0)
        fu = np.mod(u, 1.0)
        # exact screen-space distance to nearest ring / rail; tolerance = half the cell
        # extent perpendicular to the line (cells are 1 x 2 units)
        ca, sa = np.abs(np.cos(a)), np.abs(np.sin(a))
        s0 = t * self.speed
        k = np.rint(v)
        zk = np.maximum(k - s0, 1e-3)
        dk = 28.0 / zk
        ring = np.abs(d - dk) < (0.5 * ca + 1.0 * sa) * 1.02
        fu_c = u - np.rint(u)
        rail = np.abs(fu_c) * TAU * d / self.nrail < (0.5 * sa + 1.0 * ca) * 1.02
        fv = np.mod(v, 1.0)
        fog = np.clip((d - 3) / 30, 0, 1)              # 0 at vanishing point, 1 near viewer
        near = fog > 0.0
        ring &= d > 7.5
        rail &= d > 5.0

        ringidx = np.floor(v).astype(int)
        red_ring = (ringidx % 5) == 0
        # rails
        rm = rail & near & ~ring
        ch[rm] = orient(a[rm])
        co[rm] = np.where(fog[rm] > 0.55, 2, 1)
        # rings (tangent direction = radial + 90deg)
        rgm = ring & near
        ch[rgm] = orient(a[rgm] + np.pi / 2)
        lvl = np.where(red_ring[rgm], np.where(fog[rgm] > 0.5, 9, np.where(fog[rgm] > 0.22, 8, 7)),
                       np.where(fog[rgm] > 0.5, 6, np.where(fog[rgm] > 0.22, 5, 4)))
        co[rgm] = lvl
        # ring-rail crossings
        x = ring & rail & near
        ch[x] = '+'
        # panel texture: sparse hex digits on alternate tiles
        tile = (np.floor(u).astype(int) + ringidx) % 7 == 0
        dots = tile & near & ~ring & ~rail & (np.abs(fv - 0.5) * 28.0 / z < 0.6) & (np.abs(fu_c - 0.5 * np.sign(fu_c)) < 0.12) & (fog > 0.12)
        hexd = np.array(list('0123456789ABCDEF'))
        ch[dots] = hexd[(np.floor(u[dots]).astype(int) * 7 + ringidx[dots] * 3) % 16]
        co[dots] = 1

        # packets racing along rails
        rail_id = np.floor(u + 0.5).astype(int) % self.nrail
        pk = np.mod(v * 0.125 - t * 0.6 + rail_id * 0.618, 1.0)
        pm = rail & near & (pk < 0.035) & (fog > 0.1)
        ch[pm] = '#'
        co[pm] = np.where(rail_id[pm] % 3 == 0, 13, 11)
        trail = rail & near & (pk >= 0.035) & (pk < 0.08) & (fog > 0.1)
        co[trail] = np.where(rail_id[trail] % 3 == 0, 12, 10)

        # vanishing point
        core = d < 5.0
        ch[core] = ' '
        co[core] = 0
        glowc = (d < 4.5) & (d > 2.5)
        ch[glowc] = '.'
        co[glowc] = 7
        r0, c0 = int(round(cy)), int(round(cx))
        put(ch, co, r0, c0 - 1, '<+>' if int(t * 4) % 2 else '-+-', 9)

        # HUD (clear a backing box first)
        co[0:2, 0:20] = 0
        co[0:2, cols - 25:] = 0
        co[rows - 1, 0:30] = 0
        depth = t * self.speed * 12.5
        put(ch, co, 0, 1, 'DEPTH %07.1fm' % depth, 5)
        put(ch, co, 1, 1, 'VEL   %5.1f Tb/s' % (self.speed * 31 + 3 * np.sin(t)), 4)
        sub = int(depth / 250)
        put(ch, co, 0, cols - 24, 'SUBNET %02X.%02X.%02X' % (sub * 37 % 256, sub * 11 % 256, sub % 256), 8)
        put(ch, co, 1, cols - 24, 'ICE ' + ('NONE' if sub % 4 else 'DETECTED'), 7 if sub % 4 else 9)
        put(ch, co, rows - 1, 1, '> jack_in --deep --no-trace', 4)
        return ch, co

"""In-widget theme picker: preset cards with wallpaper thumbnails, drawn with cairo.

Hosted by the terminal widget (THEME header button). Applying goes through the
switcher CLI in a worker thread, so the host never blocks and the radio keeps playing.
"""
import json
import math
import shutil
from pathlib import Path
import subprocess
import sys
import threading
import time

import cairo
import brightness
from nightcity_theme import ROOT, Theme, rgb, validate

HERE = Path(__file__).parent
SOURCES = HERE / 'wallpapers/sources.json'
# The original nine presets lead the list; later presets follow alphabetically.
FIRST = ('cyberpunk', 'clair-obscur', 'nord', 'ember', 'matrix', 'academia', 'moss', 'neko', 'sakura', 'tide')
COLS, GAP, FOOTER = 3, 12, 64                 # footer: brightness sliders above the settings row
PEEK = 26                                    # how much of the next row shows, as a cue that the list scrolls
IDLE_CLOSE = 60
LED_SETTINGS = ROOT / 'led.json'              # read by led.py, which owns the hardware
LED_MODES = ('flow', 'static', 'wave', 'pulse')
FONT, MONO = 'Rajdhani', 'JetBrainsMono Nerd Font'


NEW = {'id': '+new', 'name': 'Create theme', 'description': 'Open the Theme Studio: your colours, shape and wallpaper.',
       'corners': 'square', 'radius': 0}        # the last card: not a preset, it opens the studio


def studio(theme_id=None):
    """Open the Theme Studio outside this widget's sandbox, as its own app."""
    cmd = ['systemd-run', '--user', '--quiet', '--collect', '--no-block', '--slice=app.slice', '--',
           sys.executable, str(HERE / 'theme_studio.py')] + ([theme_id] if theme_id else [])
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


class Shape:
    """Borrow the shared corner logic for any theme, not just the active one."""
    path = Theme.path

    def __init__(self, t):
        self.t = {'corners': t['corners'], 'radius': min(t['radius'], 20)}


def text(cr, s, x, y, size, col, bold=False, align='left', font=FONT, alpha=1.0, maxw=None):
    cr.select_font_face(font, cairo.FONT_SLANT_NORMAL,
                        cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(size)
    if maxw:
        while len(s) > 2 and cr.text_extents(s).x_advance > maxw:
            s = s[:-2] + '…'
    adv = cr.text_extents(s).x_advance
    if align == 'right':
        x -= adv
    elif align == 'center':
        x -= adv / 2
    cr.set_source_rgba(*col, alpha)
    cr.move_to(x, y)
    cr.show_text(s)
    return adv


class ThemePanel:
    def __init__(self, area):
        self.area = area
        self.open = False
        self.items = []
        self.pos = None                              # scroll offset in rows; None: open on the active theme's row
        self.target = 0.0
        self.wheel = 0.0
        self.moved = time.time()
        self.thumbs = {}
        self.thumb_stamp = None
        self.busy = None
        self.status = ''
        self.failed = False
        self.touched = 0
        self.dragging = None                         # monitor label while a brightness knob is held
        self.notch = 0.0
        ax, ay, aw, ah = area
        self.cw = (aw - GAP * (COLS - 1)) // COLS
        self.gh = ah - FOOTER - 6                    # height of the scrolling grid
        self.ch = (self.gh - PEEK - GAP * 3) // 3    # three full rows plus a peek at the fourth
        self.pw = round(self.ch * 9 / 16)            # portrait thumbnail width

    # ---- state
    def toggle(self):
        self.open = not self.open
        if self.open:
            self.touch()
            self.status, self.failed = '', False
            self.pos, self.wheel = None, 0.0
            presets = {}
            for p in sorted((ROOT / 'themes').glob('*.json')):
                try:
                    t = validate(json.loads(p.read_text()))
                    presets[t['id']] = t
                except (OSError, ValueError, KeyError, TypeError):
                    continue                          # A broken preset is skipped, not fatal.
            self.items = [presets[k] for k in FIRST if k in presets] + \
                         [t for k, t in presets.items() if k not in FIRST] + [NEW]
            self.load_thumbs()
            brightness.monitors()                     # detect DDC monitors once, in the background
            for m in brightness.monitors():
                threading.Thread(target=m.read, daemon=True).start()   # the buttons may have changed it

    def touch(self):
        self.touched = time.time()

    # ---- scrolling
    def limit(self):
        """Furthest scroll offset, in rows: the last row rests on the bottom edge of the grid."""
        rows = -(-len(self.items) // COLS)
        return max(0.0, rows - (self.gh + GAP) / (self.ch + GAP))

    def scroll(self, rows):
        """Move by whole rows and stop at either end; the wheel moves one row, the arrows three."""
        self.touch()
        if self.pos is None or not rows:
            return
        if rows > 0:
            goal = math.floor(self.target + 1e-6) + rows
        else:
            goal = math.ceil(self.target - 1e-6) + rows
        self.target = min(self.limit(), max(0.0, goal))
        self.moved = time.time()

    def smooth(self, delta):
        """Touchpads and high-resolution wheels report fractions of a notch; a full notch moves a row."""
        self.wheel += delta
        steps = int(self.wheel)
        if steps:
            self.wheel -= steps
            self.scroll(steps)

    def animating(self):
        return self.dragging is not None or (self.pos is not None and abs(self.target - self.pos) > .002)

    def settle(self, current):
        """Advance the scroll animation; on first draw, start with the active theme in view."""
        now = time.time()
        if self.pos is None:
            ids = [t['id'] for t in self.items]
            row = ids.index(current['id']) // COLS if current and current['id'] in ids else 0
            self.pos = self.target = min(self.limit(), max(0.0, row - 1.0))
        elif self.animating():
            self.pos += (self.target - self.pos) * (1 - math.exp(-(now - self.moved) * 16))
            if not self.animating():
                self.pos = self.target
        self.moved = now

    def expire(self):
        """Close after a minute without the pointer; True when it just closed."""
        if self.open and not self.busy and time.time() - self.touched > IDLE_CLOSE:
            self.open = False
            return True
        return False

    def load_thumbs(self):
        """Wallpaper thumbnails for the cards: each theme's own images once they are on disk
        (a theme's wallpaper is downloaded the first time it is applied, or by
        `nightcity wallpapers fetch`), else the older wallpapers/sources.json list."""
        from wallpaper import SRC, local_records
        stamps = []
        for p in (ROOT / 'themes', SRC, SOURCES):
            try:
                stamps.append(p.stat().st_mtime_ns)
            except OSError:
                stamps.append(None)
        if stamps == self.thumb_stamp:
            return
        self.thumb_stamp = stamps
        sizes = {'portrait': (self.pw, self.ch), 'landscape': (self.cw - self.pw - 2, self.ch)}
        items = [t for t in self.items if t['id'] != '+new']

        def run():
            from PIL import Image, ImageOps
            rows = []
            for t in items:
                rows += [dict(r, theme=t['id'], orientation=o) for o, r in local_records(t).items()]
            try:
                done = {(r['theme'], r['orientation']) for r in rows}
                rows += [dict(r, path=r['file']) for r in json.loads(SOURCES.read_text())
                         if (r['theme'], r['orientation']) not in done]
            except (OSError, ValueError, KeyError):
                pass
            for row in rows:
                try:
                    size = sizes[row['orientation']]
                    with Image.open(row['path']) as im:
                        im.draft('RGB', (size[0] * 2, size[1] * 2))
                        fitted = ImageOps.fit(im.convert('RGB'), size, Image.Resampling.LANCZOS,
                                              centering=tuple(row.get('centering', (.5, .5))))
                    data = bytearray(fitted.convert('RGBA').tobytes('raw', 'BGRA'))
                    surface = cairo.ImageSurface.create_for_data(data, cairo.FORMAT_RGB24, *size, size[0] * 4)
                    self.thumbs[(row['theme'], row['orientation'])] = (surface, data)
                except (OSError, ValueError, KeyError):
                    continue                          # Card falls back to its flat background.
        threading.Thread(target=run, daemon=True).start()

    # ---- geometry
    def rects(self):
        ax, ay, aw, ah = self.area
        r = {}
        pos = self.pos or 0.0
        for i, t in enumerate(self.items):
            y = ay + (i // COLS - pos) * (self.ch + GAP)
            if y + self.ch > ay and y < ay + self.gh:  # only rows inside the grid window
                r['card:' + t['id']] = (ax + (i % COLS) * (self.cw + GAP), y, self.cw, self.ch)
        by = ay + ah - 54
        for label, track in self.tracks().items():
            tx, tw = track
            r['bri:' + label] = (tx - 8, by, tw + 16, 20)  # a little slack so the ends are easy to grab
        fy = ay + ah - 24
        r['wall'] = (ax + 82, fy, 44, 20)
        r['op-'] = (ax + 216, fy, 24, 20)
        r['op+'] = (ax + 290, fy, 24, 20)
        r['pg-'] = (ax + 346, fy, 28, 20)
        r['pg+'] = (ax + 458, fy, 28, 20)
        r['rgb'] = (ax + 534, fy, 44, 20)
        r['mode'] = (ax + 584, fy, 62, 20)
        return r

    def tracks(self):
        """{monitor label: (track x, track width)}: one slider per DDC monitor, sharing the row."""
        ax, ay, aw, ah = self.area
        mons = brightness.monitors()
        if not mons:
            return {}
        x0, gap = ax + 112, 28
        slot = (aw - 112 - gap * (len(mons) - 1)) / len(mons)
        return {m.label: (x0 + i * (slot + gap) + 48, slot - 48 - 52) for i, m in enumerate(mons)}

    def monitor(self, label):
        return next((m for m in brightness.monitors() if m.label == label), None)

    def slide(self, label, x):
        """Point the knob at x (window coordinates); the monitor follows as fast as DDC allows."""
        track, m = self.tracks().get(label), self.monitor(label)
        if not track or not m:
            return
        tx, tw = track
        m.set(min(100, max(0, (x - tx) / tw * 100)))

    def drag(self, x, held):
        """Pointer moved: keep sliding while the button is held, let go otherwise."""
        if self.dragging and held:
            self.touch()
            self.slide(self.dragging, x)
            return True
        self.dragging = None
        return False

    def nudge(self, name, delta):
        """Wheel over a slider: 5% per notch, touchpad fractions accumulate. Up is brighter."""
        m = self.monitor(name[10:]) if name and name.startswith('panel:bri:') else None
        if not m:
            return False
        self.touch()
        self.notch += delta
        steps = int(self.notch)
        if steps:
            self.notch -= steps
            m.set((m.value if m.value is not None else 50) - 5 * steps)
        return True

    def hit(self, x, y):
        ax, ay, aw, ah = self.area
        for name, (bx, by, bw, bh) in self.rects().items():
            if name.startswith('card:') and not ay <= y <= ay + self.gh:
                continue                              # the clipped part of a peeking row is not clickable
            if bx <= x <= bx + bw and by <= y <= by + bh:
                return 'panel:' + name
        return None

    # ---- actions
    def click(self, name, current, x=None):
        self.touch()
        name = name[6:]
        if name.startswith('bri:'):
            self.dragging = name[4:]
            if x is not None:
                self.slide(self.dragging, x)
            return
        if name in ('pg-', 'pg+'):
            self.scroll(-3 if name == 'pg-' else 3)
            return
        if name in ('rgb', 'mode'):
            mode, on = self.led()
            if name == 'rgb':
                on = not on
            else:
                mode, on = LED_MODES[(LED_MODES.index(mode) + 1) % len(LED_MODES)], True
            try:
                LED_SETTINGS.write_text(json.dumps({'effect': mode, 'on': on}) + '\n')
                self.status, self.failed = 'RGB ' + (mode.upper() if on else 'OFF'), False
            except OSError as e:
                self.status, self.failed = str(e), True
            return
        if name == 'card:+new':
            studio()
            self.status, self.failed = 'Theme Studio opened', False
            return
        if self.busy or not current:
            return
        wall = current.get('auto_wallpaper', True)
        if name.startswith('card:'):
            self.apply(name[5:], None, wall)
        elif name == 'wall':
            self.apply(current['id'], current['opacity'], not wall)
        elif name in ('op-', 'op+'):
            value = round(min(1, max(.3, current['opacity'] + (.05 if name == 'op+' else -.05))), 2)
            if value != current['opacity']:
                self.apply(current['id'], value, wall)

    def led(self):
        """The case lighting mode and whether it is on, as led.py will read them."""
        try:
            saved = json.loads(LED_SETTINGS.read_text())
            mode, on = saved.get('effect'), saved.get('on', True) is not False
        except (OSError, ValueError, AttributeError):
            mode, on = None, True
        return (mode if mode in LED_MODES else LED_MODES[0]), on

    def apply(self, theme_id, opacity, wallpaper):
        self.busy, self.status, self.failed = theme_id, '', False
        cmd = [sys.executable, str(HERE / 'switcher.py'), theme_id, '--wallpaper', 'on' if wallpaper else 'off']
        if opacity is not None:
            cmd += ['--opacity', '%.2f' % opacity]
        self.run(cmd)

    def next_mode(self):
        """Night City <-> Clair Obscur ...: the mode changes, the colours stay."""
        self.touch()
        if self.busy:
            return
        self.busy, self.status, self.failed = 'mode', '', False
        self.run([sys.executable, str(HERE / 'switcher.py'), '--mode', 'next'])

    def run(self, cmd):
        # This panel lives in the sandboxed terminal widget (read-only home). Applying a theme
        # downloads wallpapers and writes the desktop theme, so the user manager runs it outside.
        if shutil.which('systemd-run'):
            cmd = ['systemd-run', '--user', '--quiet', '--collect', '--wait', '--pipe', '--'] + cmd

        def run():
            try:
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                lines = (result.stdout if result.returncode == 0 else result.stderr).strip().splitlines()
                self.status = lines[-1] if lines else 'Theme could not be applied'
                self.failed = result.returncode != 0
            except (OSError, subprocess.SubprocessError) as e:
                self.status, self.failed = str(e), True
            self.busy = None
        threading.Thread(target=run, daemon=True).start()

    # ---- drawing
    def draw(self, cr, current, hover):
        self.current = current
        current = current or (self.items[0] if self.items else None)
        if not current:
            return
        self.settle(current)
        rects = self.rects()
        hover = hover[6:] if hover and hover.startswith('panel:') else None
        ax, ay, aw, ah = self.area
        cr.save()
        cr.rectangle(ax - 2, ay, aw + 4, self.gh)
        cr.clip()
        for t in self.items:
            key = 'card:' + t['id']
            if key in rects:
                self.card(cr, t, rects[key], t['id'] == current['id'], hover == key)
        cr.restore()
        self.scrollbar(cr, current)
        self.footer(cr, current, rects, hover)

    def scrollbar(self, cr, current):
        limit = self.limit()
        if not limit:
            return
        ax, ay, aw, ah = self.area
        x, rows = ax + aw + 5, -(-len(self.items) // COLS)
        cr.set_source_rgba(*rgb(current['muted']), .22)
        cr.rectangle(x, ay, 3, self.gh)
        cr.fill()
        size = max(24, self.gh * (rows - limit) / rows)
        cr.set_source_rgba(*rgb(current['accent']), .9)
        cr.rectangle(x, ay + (self.gh - size) * (self.pos or 0) / limit, 3, size)
        cr.fill()

    def card(self, cr, t, rect, active, hover):
        x, y, w, h = rect
        if t['id'] == '+new':
            return self.new_card(cr, rect, hover)
        shape = Shape(t)
        bg, accent = rgb(t['background']), rgb(t['accent'])
        cr.save()
        shape.path(cr, x, y, w, h, 12)
        cr.clip()
        cr.set_source_rgb(*bg)
        cr.paint()
        px = x
        for orientation, tw in (('portrait', self.pw), ('landscape', w - self.pw - 2)):
            thumb = self.thumbs.get((t['id'], orientation))
            if thumb:
                cr.set_source_surface(thumb[0], px, y)
                cr.rectangle(px, y, tw, h)
                cr.fill()
            px += tw + 2
        scrim = cairo.LinearGradient(0, y + h * .42, 0, y + h)
        scrim.add_color_stop_rgba(0, *bg, 0)
        scrim.add_color_stop_rgba(1, *bg, .96)
        cr.set_source(scrim)
        cr.rectangle(x, y, w, h)
        cr.fill()
        text(cr, t['name'].upper(), x + 14, y + h - 13, 16, rgb(t['text']), bold=True, maxw=w - 86)
        for i, role in enumerate(('accent', 'secondary', 'warning')):
            cr.set_source_rgb(*rgb(t[role]))
            cr.rectangle(x + w - 56 + i * 15, y + h - 23, 11, 11)
            cr.fill()
        busy = self.busy == t['id']
        if active or busy:
            label = 'APPLYING' if busy else 'ACTIVE'
            pulse = .55 + .45 * abs(((time.time() * 1.6) % 2) - 1) if busy else 1
            cr.set_source_rgba(*(rgb(t['warning']) if busy else accent), pulse)
            cr.rectangle(x + w - 74, y, 74, 20)
            cr.fill()
            text(cr, label, x + w - 37, y + 14, 9, bg, bold=True, align='center', font=MONO)
        cr.restore()
        shape.path(cr, x + .5, y + .5, w - 1, h - 1, 12)
        if active:
            cr.set_source_rgba(*accent, 1)
            cr.set_line_width(2)
        elif hover:
            cr.set_source_rgba(*rgb(t['text']), .95)
            cr.set_line_width(1.5)
        else:
            cr.set_source_rgba(*rgb(t['secondary']), .30)
            cr.set_line_width(1)
        cr.stroke()

    def new_card(self, cr, rect, hover):
        """The last card: a dashed plate in the active theme that opens the Theme Studio."""
        x, y, w, h = rect
        cur = self.current or {}
        accent = rgb(cur.get('accent', '#ff2a4d'))
        txt, dim = rgb(cur.get('text', '#e6e9f2')), rgb(cur.get('muted', '#6b7089'))
        shape = Shape(cur) if cur.get('corners') else Shape({'corners': 'square', 'radius': 0})
        shape.path(cr, x + .5, y + .5, w - 1, h - 1, 12)
        cr.set_source_rgba(*accent, .14 if hover else .05)
        cr.fill_preserve()
        cr.set_dash([5, 4])
        cr.set_source_rgba(*accent, .9 if hover else .5)
        cr.set_line_width(1.2)
        cr.stroke()
        cr.set_dash([])
        cx, cy = x + w / 2, y + h / 2 - 12
        cr.set_source_rgba(*accent, 1)
        cr.set_line_width(2)
        cr.move_to(cx - 12, cy); cr.line_to(cx + 12, cy)
        cr.move_to(cx, cy - 12); cr.line_to(cx, cy + 12)
        cr.stroke()
        text(cr, 'CREATE THEME', cx, cy + 34, 15, txt if hover else accent, bold=True, align='center')
        text(cr, 'colours · shape · wallpaper', cx, cy + 52, 10, dim, align='center', font=MONO)

    def footer(self, cr, current, rects, hover):
        ax, ay, aw, ah = self.area
        accent, txt, dim, ink = (rgb(current[k]) for k in ('accent', 'text', 'muted', 'background'))
        shape = Shape(current)
        base = ay + ah - 10
        wall = current.get('auto_wallpaper', True)
        text(cr, 'WALLPAPER', ax, base, 10, dim, font=MONO)
        text(cr, 'OPACITY', ax + 150, base, 10, dim, font=MONO)
        text(cr, '%d%%' % round(current['opacity'] * 100), ax + 265, base + 1, 14, txt, bold=True, align='center')
        limit, n = self.limit(), len(self.items)
        first = min(n, int(round(self.target)) * COLS + 1)
        text(cr, '%d-%d / %d' % (first, min(n, first + 3 * COLS - 1), n), ax + 416, base, 10, txt, align='center', font=MONO)
        self.sliders(cr, current, rects, hover)
        mode, lit = self.led()
        text(cr, 'RGB', ax + 506, base, 10, dim, font=MONO)
        for key, label in (('wall', 'ON' if wall else 'OFF'), ('op-', '−'), ('op+', '+'), ('pg-', ''), ('pg+', ''),
                           ('rgb', 'ON' if lit else 'OFF'), ('mode', mode.upper())):
            bx, by, bw, bh = rects[key]
            if key.startswith('pg') and not limit:
                continue
            on = (key == 'wall' and wall) or (key == 'rgb' and lit)
            shape.path(cr, bx, by, bw, bh, 5)
            cr.set_source_rgba(*accent, .85 if on else (.30 if hover == key else .10))
            cr.fill_preserve()
            cr.set_source_rgba(*accent, .9)
            cr.set_line_width(1)
            cr.stroke()
            col = ink if on else (txt if hover == key else accent)
            if key.startswith('pg'):
                d = -1 if key == 'pg-' else 1          # up and down arrows: a screenful of rows either way
                cx, cy = bx + bw / 2, by + bh / 2
                end = self.target <= 0 if d < 0 else self.target >= limit - 1e-6
                cr.set_source_rgba(*col, .3 if end else 1)
                cr.move_to(cx - 5, cy - d * 3); cr.line_to(cx, cy + d * 4); cr.line_to(cx + 5, cy - d * 3)
                cr.close_path()
                cr.fill()
            else:
                text(cr, label, bx + bw / 2, by + 14, 11, col, bold=True, align='center')
        note, col = self.status, accent if self.failed else txt
        if hover and hover.startswith('bri:'):
            note, col = 'Drag, click or scroll. Sets the monitor backlight.', dim
        if hover and hover.startswith('card:'):
            note, col = next((t['description'] for t in self.items if t['id'] == hover[5:]), ''), dim
        elif self.busy:
            note, col = 'Applying…', dim
        elif not note:
            note, col = 'Pick a card to switch. Radio keeps playing.', dim
        text(cr, note, ax + aw, base + 1, 13, col, align='right', maxw=aw - 670)

    def sliders(self, cr, current, rects, hover):
        ax, ay, aw, ah = self.area
        accent, txt, dim, warn = (rgb(current[k]) for k in ('accent', 'text', 'muted', 'warning'))
        by = ay + ah - 54
        text(cr, 'BRIGHTNESS', ax, by + 14, 10, dim, font=MONO)
        tracks = self.tracks()
        if not tracks:
            text(cr, 'looking for monitors…', ax + 112, by + 14, 12, dim)
            return
        for label, (tx, tw) in tracks.items():
            m = self.monitor(label)
            key = 'bri:' + label
            hot = hover == key or self.dragging == label
            text(cr, label, tx - 48, by + 14, 11, txt if hot else dim, bold=True, font=MONO)
            cy = by + 10
            cr.set_source_rgba(*dim, .28)
            cr.rectangle(tx, cy - 2, tw, 4)
            cr.fill()
            if m is None or m.value is None:
                text(cr, '…' if m is None or not m.error else 'NO DDC', tx + tw + 52, by + 15, 13,
                     warn if m and m.error else dim, bold=True, align='right')
                continue
            kx = tx + tw * m.value / 100
            cr.set_source_rgba(*accent, .95)
            cr.rectangle(tx, cy - 2, kx - tx, 4)
            cr.fill()
            for i in range(1, 4):                       # quarter ticks
                cr.set_source_rgba(*dim, .5)
                cr.rectangle(tx + tw * i / 4 - .5, cy + 5, 1, 4)
                cr.fill()
            Shape(current).path(cr, kx - 5, cy - 8, 10, 16, 3)
            cr.set_source_rgba(*(txt if hot else accent), 1)
            cr.fill()
            busy = m.wanted is not None
            text(cr, '%d%%' % m.value, tx + tw + 52, by + 15, 15, warn if m.error else (txt if busy or hot else accent),
                 bold=True, align='right')

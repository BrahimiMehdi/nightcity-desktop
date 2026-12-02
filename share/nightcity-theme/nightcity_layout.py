"""Night City widget layout: which widgets are on, where they sit, how big, minimized or not.

One file says what you want:   ~/.config/nightcity/widgets.json
    monitor    output that carries the widgets (e.g. "HDMI-1"); empty or missing -> first non-primary
    order      reading order; widgets flow top to bottom, then into a new column
    widgets    per widget: enabled, scale (0.5-2), minimized
Every widget computes the same placement from that file and the live monitor geometry,
so rotating or swapping the monitor just reflows them. Too big for the screen: everything
shrinks together until it fits.

GTK widgets use `Shell` (below): placement, scaling, minimize-to-pill, a right-click menu,
Ctrl+scroll to resize, and no redraws while a window fully covers the widget.
Conky widgets are placed by `widgets.py daemon`, which writes ~/.cache/nightcity/layout.lua.
"""
import json
import math
import os
from pathlib import Path
import tempfile
import time

ROOT = Path.home() / '.config/nightcity'
CONFIG = ROOT / 'widgets.json'
CACHE = Path.home() / '.cache/nightcity'

# id -> title, systemd unit, native size (px at scale 1), kind
WIDGETS = {
    'hud':   {'title': 'HUD',        'unit': 'nightcity-conky@hud.service', 'size': (952, 640), 'kind': 'conky'},
    'term':  {'title': 'TERMINAL',   'unit': 'nightcity-term.service',      'size': (952, 540), 'kind': 'gtk'},
    'radio': {'title': 'RADIO',      'unit': 'nightcity-radio.service',     'size': (464, 316), 'kind': 'gtk'},
    'ai':    {'title': 'AI LINK',    'unit': 'nightcity-ai.service',        'size': (464, 316), 'kind': 'gtk'},
    'deck':  {'title': 'MUSIC DECK', 'unit': 'nightcity-deck.service',      'size': (952, 220), 'kind': 'gtk'},
}
# Widgets that ride inside another one, at an offset in the host's own pixels.
ATTACHED = {
    'calendar': {'title': 'CALENDAR', 'unit': 'nightcity-conky@calendar.service', 'host': 'hud',
                 'offset': (640, 36), 'size': (320, 200), 'kind': 'conky'},
}
ALL = {**WIDGETS, **ATTACHED}
PILL = (184, 30)                       # a minimized widget
SCALES = (.6, .75, .9, 1.0, 1.1, 1.25, 1.5)
DEFAULT = {'monitor': '', 'margin': 56, 'gap': 24, 'order': list(WIDGETS), 'pulse': True}


# ---- config
def load():
    try:
        raw = json.loads(CONFIG.read_text())
        if not isinstance(raw, dict):
            raw = {}
    except (OSError, ValueError):
        raw = {}
    cfg = dict(DEFAULT)
    cfg.update({k: raw[k] for k in DEFAULT if k in raw})
    cfg['order'] = [w for w in cfg['order'] if w in WIDGETS] + [w for w in WIDGETS if w not in cfg['order']]
    cfg['widgets'] = {}
    for wid in ALL:
        e = {'enabled': True, 'scale': 1.0, 'minimized': False}
        got = (raw.get('widgets') or {}).get(wid)
        if isinstance(got, dict):
            e.update({k: got[k] for k in e if k in got})
        try:
            e['scale'] = round(min(2.0, max(.5, float(e['scale']))), 2)
        except (TypeError, ValueError):
            e['scale'] = 1.0
        e['enabled'], e['minimized'] = bool(e['enabled']), bool(e['minimized'])
        cfg['widgets'][wid] = e
    return cfg


def save(cfg):
    ROOT.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ROOT, prefix='.widgets.')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(cfg, f, indent=2)
            f.write('\n')
        os.replace(tmp, CONFIG)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def update(wid=None, **changes):
    """Change one widget's entry (or top-level keys when wid is None) and save."""
    cfg = load()
    (cfg['widgets'][wid] if wid else cfg).update(changes)
    save(cfg)
    return cfg


def wants_running(wid, cfg=None):
    """Should this widget's process run? Conky has no minimized state of its own:
    a minimized conky widget is stopped and the layout daemon shows its pill."""
    cfg = cfg or load()
    e = cfg['widgets'][wid]
    if not e['enabled']:
        return False
    if wid in ATTACHED:
        host = cfg['widgets'][ATTACHED[wid]['host']]
        return host['enabled'] and not host['minimized']
    return not (ALL[wid]['kind'] == 'conky' and e['minimized'])


# ---- geometry
def monitors():
    import gi
    gi.require_version('Gdk', '3.0')
    from gi.repository import Gdk
    d = Gdk.Display.get_default()
    out = []
    for i in range(d.get_n_monitors()):
        m = d.get_monitor(i)
        g = m.get_geometry()
        out.append({'name': m.get_model() or 'monitor-%d' % i, 'index': i, 'x': g.x, 'y': g.y,
                    'w': g.width, 'h': g.height, 'primary': m.is_primary()})
    return out


def pick(cfg, mons):
    named = [m for m in mons if m['name'] == cfg['monitor']]
    if named:
        return named[0]
    return ([m for m in mons if not m['primary']] or mons)[0]


def _flow(cfg, mon, fit, force=False):
    margin, gap = cfg['margin'], cfg['gap']
    boxes = []
    for wid in cfg['order']:
        e = cfg['widgets'][wid]
        if not e['enabled']:
            continue
        if e['minimized']:
            boxes.append((wid, PILL[0], PILL[1], 1.0, True))
        else:
            w, h = WIDGETS[wid]['size']
            s = e['scale'] * fit
            boxes.append((wid, round(w * s), round(h * s), s, False))
    if not boxes:
        return {}
    boxes.sort(key=lambda b: not b[4])           # minimized pills gather in a tray on top
    colw = max(b[1] for b in boxes)
    rows = []                                    # [boxes, width, height]
    for b in boxes:                              # narrow widgets share a row when they fit
        if rows and rows[-1][0][-1][4] != b[4]:
            rows.append([[b], b[1], b[2]])       # the tray never shares a row with a widget
        elif rows and rows[-1][1] + gap + b[1] <= colw + 4:     # +4: rounding at odd scales
            rows[-1][0].append(b)
            rows[-1][1] += gap + b[1]
            rows[-1][2] = max(rows[-1][2], b[2])
        else:
            rows.append([[b], b[1], b[2]])
    avail = mon['h'] - 2 * margin
    cols = []                                    # [rows, height]; first column with room wins
    for r in rows:
        if r[2] > avail and not force:
            return None
        for c in cols:
            if c[1] + gap + r[2] <= avail:
                c[0].append(r)
                c[1] += gap + r[2]
                break
        else:
            cols.append([[r], r[2]])
    total = len(cols) * colw + (len(cols) - 1) * gap
    if total > mon['w'] - 48 and not force:
        return None
    x0 = mon['x'] + max(0, (mon['w'] - total) // 2)
    out = {}
    for ci, c in enumerate(cols):
        x, y = x0 + ci * (colw + gap), mon['y'] + margin
        for r in c[0]:
            rx = x
            for wid, w, h, s, mini in r[0]:
                out[wid] = (rx, y, w, h, s, mini)
                rx += w + gap
            y += r[2] + gap
    return out


def compute(cfg=None, mons=None):
    """{widget id: placement}; disabled widgets are absent."""
    cfg = cfg or load()
    mons = mons or monitors()
    mon = pick(cfg, mons)
    fit, placed = 1.0, None
    for _ in range(16):
        placed = _flow(cfg, mon, fit)
        if placed is not None:
            break
        fit *= .94
    if placed is None:
        placed = _flow(cfg, mon, fit, force=True)
    common = {'monitor': mon['name'], 'head': mon['index'], 'mx': mon['x'], 'my': mon['y']}
    out = {wid: dict(x=x, y=y, w=w, h=h, scale=round(s, 3), minimized=mini, **common)
           for wid, (x, y, w, h, s, mini) in placed.items()}
    for wid, a in ATTACHED.items():
        host = out.get(a['host'])
        if not cfg['widgets'][wid]['enabled'] or not host or host['minimized']:
            continue
        s = host['scale']
        out[wid] = dict(x=host['x'] + round(a['offset'][0] * s), y=host['y'] + round(a['offset'][1] * s),
                        w=round(a['size'][0] * s), h=round(a['size'][1] * s), scale=s, minimized=False, **common)
    return out


# ---- frame timing
BEAT = 12        # Hz: the shared frame grid for every animated widget
IDLE = {'slow': False}   # set by the Shell while you are away: animations run at a third of their rate
IDLE_AFTER = 180         # seconds without input before the widgets dim
DIM = .6                 # how much of a widget fades while dimmed


class Beat:
    """Call fn on a wall-clock grid shared by all widget processes (multiples of 1/BEAT s),
    until it returns a falsy value or cancel() is called. Under a compositor every widget
    redraw costs a whole composited frame; landing on the same grid lets one frame carry
    the redraws of several widgets instead of each forcing its own.
    Rates above BEAT (smooth scrolling) keep a plain timer."""

    def __init__(self, fps, fn):
        from gi.repository import GLib
        self.GLib, self.fn, self.fps = GLib, fn, fps
        self.k = max(1, round(BEAT / fps)) if 0 < fps <= BEAT else 0
        self.id, self.cancelled = None, False
        self._arm()

    def _arm(self):
        if self.k == 0:
            delay = max(16, int(1000 / max(self.fps, 1)))
        else:
            period, now = self.k * (3 if IDLE['slow'] else 1) / BEAT, time.time()
            wait = (math.floor(now / period) + 1) * period - now
            if wait < .004:
                wait += period
            delay = int(wait * 1000) + 1
        self.id = self.GLib.timeout_add(delay, self._fire)

    def _fire(self):
        self.id = None
        if self.fn() and not self.cancelled:
            self._arm()
        return False

    def cancel(self):
        self.cancelled = True
        if self.id:
            self.GLib.source_remove(self.id)
            self.id = None


def mix(a, b, f):
    return tuple(x + (y - x) * f for x, y in zip(a, b))


_pulse = {'stamp': None, 'on': True}


def load_pulse():
    """widgets.json "pulse": false switches the music glow off (re-read when the file changes)."""
    try:
        stamp = CONFIG.stat().st_mtime_ns
    except OSError:
        return True
    if stamp != _pulse['stamp']:
        _pulse['stamp'] = stamp
        try:
            _pulse['on'] = json.loads(CONFIG.read_text()).get('pulse', True) is not False
        except (OSError, ValueError, AttributeError):
            _pulse['on'] = True
    return _pulse['on']


# ---- GTK widgets
class Shell:
    """Hosts one GTK widget window in the layout. Create it in the window's __init__
    *before* the widget connects its own handlers: it runs first, scales the drawing
    and the pointer coordinates, and takes over the window when minimized.

    proxy=True: a stand-in window for a widget that lives in another process (conky);
    it only ever shows the pill, and only while that widget is minimized."""

    def __init__(self, win, wid, proxy=False):
        import gi
        gi.require_version('Gdk', '3.0')
        gi.require_version('Gtk', '3.0')
        from gi.repository import Gdk, GLib
        self.Gdk = Gdk
        self.win, self.id, self.proxy = win, wid, proxy
        self.W, self.H = ALL[wid]['size']
        self.scale, self.minimized, self.covered, self.place = 1.0, False, False, None
        self.hover = False
        self.stamp = None
        self._queue = win.queue_draw
        win.queue_draw = self.queue_draw         # widgets' own redraws stop while hidden
        win.set_default_size(self.W, self.H)
        win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                       | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK
                       | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        win.connect('draw', self._draw)
        win.connect('button-press-event', self._press)
        win.connect('button-release-event', self._xy)
        win.connect('motion-notify-event', self._motion)
        win.connect('scroll-event', self._scroll)
        win.connect('leave-notify-event', self._leave)
        screen = Gdk.Screen.get_default()
        screen.connect('monitors-changed', lambda *_: GLib.idle_add(self.apply, True))
        screen.connect('size-changed', lambda *_: GLib.idle_add(self.apply, True))
        from nightcity_theme import Theme
        self.theme = Theme({})
        self.wnck = None
        self.started = False
        self.apply(True)
        self.started = True                      # the widget shows itself the first time
        GLib.timeout_add(1000, self._poll)
        # the shared layer on top of every widget: the music pulse, idle dimming, the theme sweep
        from nightcity_kit import Audio
        self.audio = Audio()
        self.pulse = 0.0                         # what the border shows now (0..1)
        self.dim = 0.0                           # 0 awake .. 1 dimmed
        self.swept = False
        if not proxy:
            win.connect_after('draw', self._overlay)
            self.beat = Beat(BEAT, self._live)
            # The widget connects its own draw handler after this: catch it, so a theme change can
            # draw the widget in both looks and wash from one to the other (nightcity_wash.py).
            self._paint = None
            plain = win.connect

            def connect(signal, cb, *args):
                if signal == 'draw' and self._paint is None:
                    self._paint = (cb, args)
                    return plain('draw', self._washed)
                return plain(signal, cb, *args)
            win.connect = connect

    # -- placement
    def apply(self, force=False):
        try:
            stamp = CONFIG.stat().st_mtime_ns
        except OSError:
            stamp = None
        if stamp == self.stamp and not force:
            return False
        self.stamp = stamp
        place = compute().get(self.id)
        if place is None or (self.proxy and not place['minimized']):
            self.place = place
            self.win.hide()
            return False
        if place != self.place and not self.proxy:
            try:
                self.mon_h = next(m['h'] for m in monitors() if m['index'] == place['head'])
            except (StopIteration, KeyError):
                self.mon_h = 1080
        if place != self.place:
            self.place = place
            self.minimized = place['minimized']
            self.scale = 1.0 if self.minimized else place['scale']
            self.win.resize(place['w'], place['h'])
            self.win.move(place['x'], place['y'])
            self._queue()
        if not self.win.get_visible() and (self.proxy or self.started):
            self.win.show_all()
        return False

    def set(self, wid=None, **changes):
        update(wid or self.id, **changes)
        self.apply(True)

    # -- the shared layer
    def _live(self):
        """12 Hz: follow the music, notice the person leaving or coming back.
        Redraws only what changed: the corner for the pulse, everything for dimming."""
        from nightcity_kit import idle_ms
        from nightcity_theme import Theme
        if self.proxy:
            return True
        idle = idle_ms()
        away = idle is not None and idle > IDLE_AFTER * 1000
        IDLE['slow'] = away and self.dim > .9
        goal = 1.0 if away else 0.0
        full = False
        if self.dim != goal:                     # fade out over ~1.5 s, wake in ~.3 s
            step = .06 if away else .3
            self.dim = min(goal, self.dim + step) if goal > self.dim else max(goal, self.dim - step)
            full = True
        level = self.audio.read()
        goal = min(1.0, self.audio.bass * 1.4) if level > .01 and load_pulse() else 0.0
        pulse = self.pulse + (goal - self.pulse) * .35   # eased: it breathes, it does not flicker
        changed = abs(pulse - self.pulse) > .015
        self.pulse = pulse if pulse > .01 else 0.0
        if full:
            self.queue_draw()
        elif changed and self.active:
            self.queue_area(0, 0, 80, 48)        # the top-left corner accent
            if self.theme.vibe == 'clair-obscur':   # its gilt frame has a bracket in every corner
                for r in ((self.W - 36, 0, 36, 36), (0, self.H - 36, 36, 36), (self.W - 36, self.H - 36, 36, 36)):
                    self.queue_area(*r)
        return True

    def _washed(self, w, cr):
        """The widget's own drawing; during a theme wash, drawn in both looks and mixed along the front."""
        from nightcity_theme import Theme
        cb, args = self._paint
        wash = Theme.wash
        if not wash or time.time() > wash[1] or not self.place:
            return cb(w, cr, *args)
        from nightcity_wash import blend, mask
        cr.push_group()
        cb(w, cr, *args)
        new = cr.pop_group()
        Theme.swap(True)
        try:
            cr.push_group()
            cb(w, cr, *args)
            old = cr.pop_group()
        finally:
            Theme.swap(False)
        p = self.place
        blend(cr, new, old, mask(self.W, self.H, p['x'] - p.get('mx', 0), p['y'] - p.get('my', 0),
                                 time.time() - wash[0], getattr(self, 'mon_h', 1080), self.scale))
        return False

    def _overlay(self, _w, cr):
        if self.minimized or self.proxy:
            return False
        import cairo
        from nightcity_theme import Theme, rgb
        t = self.theme.t
        if not t:
            return False
        W, H = self.W, self.H
        cr.save()
        cr.identity_matrix()
        if self.scale != 1:
            cr.scale(self.scale, self.scale)
        cr.reset_clip()
        accent, secondary = rgb(t['accent']), rgb(t['secondary'])
        if self.pulse > .02:                     # the music warms the widget's own corner accent, nothing more
            self.theme.corner(cr, W, H)
            path = cr.copy_path()
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_source_rgba(*accent, .18 * self.pulse)
            cr.set_line_width(6)
            cr.stroke()
            cr.append_path(path)
            cr.set_source_rgba(*mix(accent, rgb(t['text']), .35 * self.pulse), .9 * self.pulse)
            cr.set_line_width(2)
            cr.stroke()
        if self.dim > 0:                         # away: the whole widget fades back into the wallpaper
            cr.set_operator(cairo.OPERATOR_DEST_OUT)
            cr.set_source_rgba(0, 0, 0, DIM * self.dim)
            cr.paint()
        cr.restore()
        return False

    # -- visibility
    def _poll(self):
        self.apply()
        covered = self._is_covered()
        if covered != self.covered:
            self.covered = covered
            if not covered:
                self._queue()                      # catch up on what changed while hidden
        return True

    def _is_covered(self):
        """A normal window on this workspace fully contains this widget."""
        if not self.place or not self.win.get_visible():
            return False
        try:
            if self.wnck is None:
                import gi
                gi.require_version('Wnck', '3.0')
                from gi.repository import Wnck
                self.Wnck = Wnck
                self.wnck = Wnck.Screen.get_default()
                self.wnck.force_update()
            Wnck = self.Wnck
            ws = self.wnck.get_active_workspace()
            p = self.place
            for w in self.wnck.get_windows():
                if w.is_minimized() or w.get_window_type() not in (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG):
                    continue
                if ws is not None and not w.is_visible_on_workspace(ws):
                    continue
                x, y, ww, hh = w.get_geometry()
                if x <= p['x'] and y <= p['y'] and x + ww >= p['x'] + p['w'] and y + hh >= p['y'] + p['h']:
                    return True
        except Exception:
            return False
        return False

    def queue_draw(self):
        if not self.covered and not self.minimized:
            self._queue()

    def queue_area(self, x, y, w, h):
        """Redraw only part of the widget (widget coordinates): less for the compositor to push."""
        if self.covered or self.minimized:
            return
        s = self.scale
        self.win.queue_draw_area(int(x * s) - 1, int(y * s) - 1, math.ceil(w * s) + 2, math.ceil(h * s) + 2)

    @property
    def active(self):
        """False while nothing of the widget's content is on screen."""
        return not (self.covered or self.minimized)

    # -- events (they run before the widget's own handlers)
    def _draw(self, _w, cr):
        if self.minimized:
            self.draw_pill(cr)
            return True
        if self.scale != 1:
            cr.scale(self.scale, self.scale)
        return False

    def _xy(self, _w, ev):
        if self.minimized:
            return True
        if self.scale != 1:
            ev.x /= self.scale
            ev.y /= self.scale
        return False

    def _press(self, w, ev):
        if ev.button == 3:
            self.menu(ev)
            return True
        if self.minimized:
            if ev.button == 1:
                self.set(minimized=False)
            return True
        return self._xy(w, ev)

    def _motion(self, w, ev):
        if self.minimized:
            if not self.hover:
                self.hover = True
                self._set_cursor('pointer')
                self._queue()
            return True
        return self._xy(w, ev)

    def _leave(self, *_):
        if self.minimized and self.hover:
            self.hover = False
            self._set_cursor(None)
            self._queue()
        return self.minimized

    def _scroll(self, w, ev):
        if ev.state & self.Gdk.ModifierType.CONTROL_MASK and not self.minimized:
            Gdk = self.Gdk
            if ev.direction == Gdk.ScrollDirection.UP:
                step = 1
            elif ev.direction == Gdk.ScrollDirection.DOWN:
                step = -1
            elif ev.direction == Gdk.ScrollDirection.SMOOTH and abs(ev.delta_y) > .3:
                step = -1 if ev.delta_y > 0 else 1
            else:
                return True
            cur = load()['widgets'][self.id]['scale']
            self.set(scale=round(min(2.0, max(.5, cur + .05 * step)), 2))
            return True
        return self._xy(w, ev)

    def _set_cursor(self, name):
        gw = self.win.get_window()
        if gw:
            gw.set_cursor(self.Gdk.Cursor.new_from_name(gw.get_display(), name) if name else None)

    # -- minimized look
    def draw_pill(self, cr):
        import cairo
        from nightcity_theme import rgb
        t = self.theme.t or {'background': '#0d0f1a', 'accent': '#ff2a4d', 'text': '#e6e9f2',
                             'muted': '#6b7089', 'opacity': .8}
        w, h = self.win.get_size()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        self.theme.path(cr, .5, .5, w - 1, h - 1, 8)
        cr.set_source_rgba(*rgb(t['background']), max(.6, t.get('opacity', .8)))
        cr.fill_preserve()
        cr.set_source_rgba(*rgb(t['accent']), 1 if self.hover else .7)
        cr.set_line_width(1)
        cr.stroke()
        cr.set_source_rgba(*rgb(t['accent']), 1)
        cr.rectangle(10, 9, 3, h - 18)
        cr.fill()
        face, size = self.theme.face('Rajdhani', 14)
        cr.select_font_face(face, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(size)
        cr.set_source_rgba(*rgb(t['text'] if self.hover else t['accent']), 1)
        cr.move_to(20, h / 2 + 5)
        cr.show_text(self.theme.label(ALL[self.id]['title']))
        cr.select_font_face('JetBrainsMono Nerd Font', cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10)
        cr.set_source_rgba(*rgb(t['muted']), 1)
        label = 'OPEN' if self.hover else '▢'
        cr.move_to(w - 12 - cr.text_extents(label).x_advance, h / 2 + 4)
        cr.show_text(label)

    # -- right-click menu
    def menu(self, ev):
        from gi.repository import Gtk
        cfg = load()
        me = cfg['widgets'][self.id]
        m = Gtk.Menu()

        def add(menu, item, cb=None):
            if cb:
                item.connect('activate', lambda *_: cb())
            menu.append(item)
            return item

        title = Gtk.MenuItem(label=ALL[self.id]['title'])
        title.set_sensitive(False)
        m.append(title)
        add(m, Gtk.MenuItem(label='Restore' if me['minimized'] else 'Minimize'),
            lambda: self.set(minimized=not me['minimized']))
        size = add(m, Gtk.MenuItem(label='Size'))
        sub, group = Gtk.Menu(), None
        for s in SCALES:
            it = Gtk.RadioMenuItem.new_with_label_from_widget(group, '%d%%' % round(s * 100))
            group = group or it
            it.set_active(abs(me['scale'] - s) < .01)
            it.connect('toggled', lambda i, s=s: i.get_active() and self.set(scale=s))
            sub.append(it)
        sub.append(Gtk.SeparatorMenuItem())
        hint = Gtk.MenuItem(label='Ctrl + scroll: fine steps')
        hint.set_sensitive(False)
        sub.append(hint)
        size.set_submenu(sub)
        add(m, Gtk.SeparatorMenuItem())
        shown = add(m, Gtk.MenuItem(label='Widgets'))
        sub = Gtk.Menu()
        for wid, meta in ALL.items():
            it = Gtk.CheckMenuItem(label=meta['title'])
            it.set_active(cfg['widgets'][wid]['enabled'])
            it.connect('toggled', lambda i, wid=wid: self.set(wid, enabled=i.get_active()))
            sub.append(it)
        sub.append(Gtk.SeparatorMenuItem())
        for label, mini in (('Minimize all', True), ('Restore all', False)):
            it = Gtk.MenuItem(label=label)
            it.connect('activate', lambda _i, mini=mini: self._all(minimized=mini))
            sub.append(it)
        shown.set_submenu(sub)
        mons = monitors()
        if len(mons) > 1:
            where = add(m, Gtk.MenuItem(label='Monitor'))
            sub, group = Gtk.Menu(), None
            current = pick(cfg, mons)['name']
            for mon in mons:
                it = Gtk.RadioMenuItem.new_with_label_from_widget(
                    group, '%s  (%dx%d%s)' % (mon['name'], mon['w'], mon['h'], ', primary' if mon['primary'] else ''))
                group = group or it
                it.set_active(mon['name'] == current)
                it.connect('toggled', lambda i, n=mon['name']: i.get_active() and self.set_top(monitor=n))
                sub.append(it)
            where.set_submenu(sub)
        glow = Gtk.CheckMenuItem(label='Music glow')
        glow.set_active(cfg.get('pulse', True) is not False)
        glow.connect('toggled', lambda i: self.set_top(pulse=i.get_active()))
        m.append(glow)
        add(m, Gtk.MenuItem(label='Reset sizes and restore all'), self._reset)
        m.show_all()
        self._menu = m                           # keep a reference while it is open
        m.popup_at_pointer(ev)

    def set_top(self, **changes):
        cfg = load()
        cfg.update(changes)
        save(cfg)
        self.apply(True)

    def _all(self, **changes):
        cfg = load()
        for wid in WIDGETS:
            cfg['widgets'][wid].update(changes)
        save(cfg)
        self.apply(True)

    def _reset(self):
        cfg = load()
        for e in cfg['widgets'].values():
            e.update(scale=1.0, minimized=False)
        save(cfg)
        self.apply(True)

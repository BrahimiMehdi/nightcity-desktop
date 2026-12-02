#!/usr/bin/env python3
"""Night City TERMINAL — animated ASCII "terminal widget" for the middle of the portrait screen.

Animations are plugins in ./anims/*.py (loaded in filename order). Each plugin defines
`class Anim` (see anims/README.md for the contract): it fills a character grid plus a
palette-index grid every frame; this host turns that into crisp monospace text with cairo.

Modes that paint instead of typing (see VIBES in nightcity_theme.py) swap the ASCII grid
for a picture: looping video clips from the mode's folder (video_canvas.py; for Clair
Obscur that is ~/Videos/Clair Obscur), then GLSL fragment shaders from
./shaders/<vibe>/*.frag (shader_canvas.py, contract in shaders/README.md).
Same header, same controls. MODE, shown beside THEME while the picker is open, switches mode.
While a clip plays, ASCII (or FX) in the header toggles the mode's treatment of it: typed out
on the character grid in the theme's colours, or painted through shaders/<vibe>/film.glsl.

Header controls:  [<] [>]  previous / next animation,  AUTO  cycle every 5 min,
                  BG  toggle dark terminal background vs. floating hologram,
                  THEME  swap the animation for the theme picker (click again to close),
                  GIT  swap it for your GitHub city: contributions, live feed, open PRs
                  (github_view.py; follows the theme and the mode like everything else).
Mouse wheel over the widget also switches animation.

Flags:  --render out.png [--anim N] [--t SECONDS] [--themes | --github]   draw one frame and exit
        --list                                     list loaded animations
State:  ~/.config/nightcity/term.json
"""
import importlib.util
import json
import os
import sys
import time
import traceback
from types import SimpleNamespace

import cairo
import numpy as np
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ANIM_DIR = os.path.join(HERE, 'anims')
STATE = os.path.expanduser('~/.config/nightcity/term.json')

X, Y, W, H = 64, 724, 952, 540
HEADER = 34
PAD = 14
AUTO_EVERY = 300
FONT = 'JetBrainsMono Nerd Font'
FONT_SIZE = 11.5
CELL_H = 14

RED = (1.00, 0.165, 0.302)
TEAL = (0.176, 0.886, 0.902)
INK = (0.051, 0.059, 0.102)
TXT = (0.902, 0.914, 0.949)
DIM = (0.42, 0.44, 0.54)
AMB = (1.00, 0.72, 0.30)

def palette():
    """Palette shared by all plugins: index -> (rgb, alpha). 0 = empty cell.
    Built per frame so the animation follows the live theme colours."""
    return [
        None,
        (DIM, 0.35), (DIM, 0.65), (DIM, 1.0),          # 1-3  dim steel
        (TEAL, 0.35), (TEAL, 0.65), (TEAL, 1.0),       # 4-6  teal
        (RED, 0.35), (RED, 0.65), (RED, 1.0),          # 7-9  red
        (TXT, 0.65), (TXT, 1.0),                       # 10-11 white
        (AMB, 0.65), (AMB, 1.0),                       # 12-13 amber
    ]


def load_anims(vibe=None):
    """ASCII plugins: anims/*.py for Night City, anims/<vibe>/*.py for another mode."""
    anims = []
    folder = os.path.join(ANIM_DIR, vibe) if vibe else ANIM_DIR
    if not os.path.isdir(folder):
        return anims
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith('.py') or fn.startswith('_'):
            continue
        path = os.path.join(folder, fn)
        try:
            spec = importlib.util.spec_from_file_location('nc_anim_%s_%s' % (vibe or '', fn[:-3]), path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, 'Anim'):
                anims.append(mod.Anim)
        except Exception:
            traceback.print_exc()
    return anims


def wrap(s, width):
    return [s[i:i + width] for i in range(0, len(s), width)]


def chamfer(cr, x, y, w, h, c):
    return _THEME.path(cr, x, y, w, h, c)


def rgba(cr, c, a=1.0):
    cr.set_source_rgba(c[0], c[1], c[2], a)


def text(cr, s, x, y, size, col, bold=False, align='left', font='Rajdhani', alpha=1.0, italic=False):
    font, size = _THEME.face(font, size)
    cr.select_font_face(font, cairo.FONT_SLANT_ITALIC if italic else cairo.FONT_SLANT_NORMAL,
                        cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(size)
    adv = cr.text_extents(s).x_advance
    if align == 'right':
        x -= adv
    elif align == 'center':
        x -= adv / 2
    rgba(cr, col, alpha)
    cr.move_to(x, y)
    cr.show_text(s)
    return adv


class Host:
    """Owns the animation list, the grid geometry and the drawing; no GTK in here."""

    def __init__(self):
        self.classes = load_anims()
        st = self.load_state()
        self.indices = {'ascii': st.get('index', 0), **st.get('shader', {})}
        self.gdk_window = None                    # owns the GL context; set by whoever shows us
        self.canvas = None
        self.gl_error = None
        self.shader = None
        self.video = None
        self.typed = None                         # the clip-to-characters converter, per clip
        self.mouse = None
        self.vibe = None
        self.mode = 'ascii'
        self.items = self.classes
        self.index = 0
        self.auto = st.get('auto', False)
        self.fx = st.get('fx', True)              # draw video clips through the mode's film shader
        self.film = None                          # path of the film shader in use, once compiled
        self.solid = st.get('solid', True)
        self.switched_at = time.time()
        self.t0 = time.time()
        self.hover = None
        self.error = None
        # cell metrics
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 10, 10)
        cr = cairo.Context(surf)
        cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(FONT_SIZE)
        self.cw = cr.text_extents('M').x_advance
        self.area = (PAD, HEADER + 6, W - 2 * PAD, H - HEADER - 6 - PAD)
        self.cols = int(self.area[2] // self.cw)
        self.rows = int(self.area[3] // CELL_H)
        self.panel = ThemePanel(self.area)
        self.github = github_view.GitHubView(self.area, self.cols, self.rows, self.cw, CELL_H)
        if st.get('github'):
            self.github.toggle(True)
        self.anim = None
        self.sync_vibe()

    # ---- state
    def load_state(self):
        try:
            return json.load(open(STATE))
        except (OSError, ValueError):
            return {}

    def save_state(self):
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        self.indices[self.mode] = self.index
        json.dump({'index': self.indices['ascii'], 'auto': self.auto, 'solid': self.solid, 'fx': self.fx,
                   'github': self.github.open,
                   'shader': {k: v for k, v in self.indices.items() if k != 'ascii'}}, open(STATE, 'w'))

    # ---- what the panel shows: ASCII plugins, or the active vibe's shaders
    def sync_vibe(self):
        """Follow the preset: pick the picture set of its vibe. True when it changed."""
        vibe = _THEME.vibe
        if vibe == self.vibe:
            return False
        self.indices[self.mode] = self.index
        self.vibe = vibe
        painted = VIBES[vibe]['canvas'] == 'shader'
        typed = load_anims(vibe) if painted else []          # the mode's own ASCII pieces come first
        shaders = shader_canvas.available(vibe) if painted and not self.gl_error else []
        clips = video_canvas.available(VIBES[vibe].get('videos')) if painted else []
        if typed or clips or shaders:
            self.mode, self.items = vibe, typed + clips + shaders
        else:
            self.mode, self.items = 'ascii', self.classes
        self.index = min(self.indices.get(self.mode, 0), max(0, len(self.items) - 1))
        self.switched_at = time.time()
        self.make()
        return True

    def gl_failed(self, e):
        """No usable GPU context: say so once and keep the panel alive on the ASCII set."""
        self.gl_error = '%s: %s' % (type(e).__name__, e)
        print('shader canvas unavailable, using ASCII animations:', self.gl_error, file=sys.stderr)
        self.canvas, self.shader, self.film = None, None, None
        if self.video:
            return                                 # the clip simply plays unfiltered
        self.items = [p for p in self.items if not str(p).endswith('.frag')] if self.mode != 'ascii' else self.items
        if not self.items:
            self.mode, self.items = 'ascii', self.classes
        self.index = min(self.indices.get(self.mode, 0), max(0, len(self.items) - 1))
        self.make()

    def make(self):
        self.error = None
        self.anim = self.shader = None
        self.film = self.typed = None
        if self.video:
            self.video.close()
            self.video = None
        self.t0 = time.time()
        if not self.items:
            return
        if self.mode != 'ascii' and not isinstance(self.items[self.index], type):
            path = self.items[self.index]
            if not path.endswith('.frag'):
                try:
                    self.video = video_canvas.VideoCanvas(path, self.area[2], self.area[3])
                    self.shader = {'name': video_canvas.title(path), 'file': 'film', 'fps': self.video.fps}
                except Exception as e:
                    self.error = str(e) if isinstance(e, video_canvas.VideoError) else '%s: %s' % (type(e).__name__, e)
                    print(self.error, file=sys.stderr)
                return
            if self.gdk_window is None:
                return                             # compiled on the first draw, once there is a window
            try:
                if self.canvas is None:
                    self.canvas = shader_canvas.ShaderCanvas(self.gdk_window, self.area[2], self.area[3])
                self.canvas.load(path)
                self.shader = shader_canvas.meta(path)
            except shader_canvas.ShaderError as e:
                self.error = '%s: %s' % (os.path.basename(path), ' '.join(str(e).split()))
                print(self.error, file=sys.stderr)
            except Exception as e:                 # no GL here at all
                traceback.print_exc()
                self.gl_failed(e)
            return
        try:
            self.anim = self.items[self.index](self.cols, self.rows)
        except Exception as e:
            self.anim = None
            self.error = '%s: %s' % (type(e).__name__, e)
            traceback.print_exc()

    def treatment(self):
        """How the mode draws its clips while FX is on: 'ascii', 'shader', or None for neither."""
        kind = VIBES.get(self.mode, {}).get('clips')
        return kind if kind == 'ascii' or (kind == 'shader' and self.film_path()) else None

    def film_path(self):
        path = os.path.join(shader_canvas.SHADER_DIR, self.mode, 'film.glsl')
        return path if os.path.isfile(path) else None

    def ensure_film(self):
        """Compile the mode's film shader for the playing clip; True when it is ready."""
        if self.film:
            return True
        path = self.film_path()
        if not (path and self.fx and self.treatment() == 'shader' and self.gdk_window is not None) \
                or self.gl_error or self.film is False:
            return False
        try:
            if self.canvas is None:
                self.canvas = shader_canvas.ShaderCanvas(self.gdk_window, self.area[2], self.area[3])
            self.canvas.load(path)
            self.film = path
        except shader_canvas.ShaderError as e:
            self.film = False                      # say why once, then play the clip plain
            print('film.glsl: ' + ' '.join(str(e).split()), file=sys.stderr)
        except Exception as e:
            traceback.print_exc()
            self.gl_failed(e)
        return bool(self.film)

    def switch(self, step):
        if not self.items:
            return
        self.index = (self.index + step) % len(self.items)
        self.switched_at = time.time()
        self.make()
        self.save_state()

    def fps(self):
        if self.panel.open:
            return 60 if self.panel.animating() else 4
        if self.github.open:
            return self.github.fps()
        if self.video and self.fx and self.treatment() == 'ascii':
            return min(self.video.fps, 15)        # typing a frame costs more than showing one
        if self.mode != 'ascii' and self.anim is None:
            return self.shader['fps'] if self.shader else 2
        return getattr(self.anim, 'fps', 12) if self.anim else 2

    def maybe_auto(self):
        if self.auto and not self.panel.open and not self.github.open and len(self.items) > 1 and time.time() - self.switched_at > AUTO_EVERY:
            self.switch(1)

    # ---- header hit boxes
    def buttons(self):
        right = W - 18
        b = {}
        names = [('next', 30), ('prev', 30), ('auto', 54), ('bg', 40), ('theme', 62)]
        if self.video and self.mode != 'ascii' and self.treatment():
            names.append(('fx', 58 if self.treatment() == 'ascii' else 40))
        names.append(('git', 44))
        for name, wdt in names:
            right -= wdt
            b[name] = (right, 8, wdt - 6, 20)
        # The picker replaces the animation, so its controls step aside too.
        if self.panel.open:
            tx = b['theme'][0]
            return {'theme': b['theme'], 'mode': (tx - 150, 8, 138, 20)}
        if self.github.open:                      # no animation to step through: keep what still applies
            return {k: b[k] for k in ('bg', 'theme', 'git')}
        return b

    def hit(self, x, y):
        if self.panel.open:
            name = self.panel.hit(x, y)
            if name:
                return name
        for name, (bx, by, bw, bh) in self.buttons().items():
            if bx <= x <= bx + bw and by <= y <= by + bh:
                return name
        if self.github.open:
            return self.github.hit(x, y)
        return None

    def toggle_github(self):
        self.github.toggle()
        self.save_state()

    def kit(self):
        """What the GitHub view paints with: the live theme roles and the host's own drawing."""
        return SimpleNamespace(accent=RED, secondary=TEAL, ink=INK, text_col=TXT, muted=DIM, warn=AMB,
                               vibe=_THEME.vibe, text=text, blit=self.blit, path=chamfer,
                               corners=(_THEME.t or {}).get('corners', 'cut'), ui=_KIT)

    # ---- drawing
    def draw(self, cr, t=None, wait=0.0):
        self.sync_vibe()
        if self.video:
            self.video.play(not (self.panel.open or self.github.open))
        if self.mode != 'ascii' and self.anim is None and self.video is None and self.shader is None and self.error is None and self.gdk_window is not None:
            self.make()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        chamfer(cr, 0.5, 0.5, W - 1, H - 1, 16)
        rgba(cr, (0.027, 0.031, 0.051) if not _THEME.t or _THEME.t["id"] == "cyberpunk" else INK, _THEME.alpha(0.90) if self.solid else 0.0)
        cr.fill_preserve()
        rgba(cr, TEAL, 0.22 if self.solid else 0.10)
        cr.set_line_width(1)
        cr.stroke()
        rgba(cr, RED, 0.9)
        cr.set_line_width(2)
        _THEME.corner(cr, W, H)
        cr.stroke()

        # header bar
        rgba(cr, RED)
        cr.rectangle(24, 11, 3, 16)
        cr.fill()
        painted = self.mode != 'ascii' and self.anim is None
        name = getattr(self.anim, 'name', 'NO SIGNAL') if self.anim else _THEME.label('NO SIGNAL')
        sub = getattr(self.anim, 'file', '') if self.anim else ''
        if painted and self.shader:
            name, sub = self.shader['name'], self.shader['file']
        if self.panel.open:
            name, sub = 'THEME SELECT', '%d presets · scroll for more' % len([t for t in self.panel.items if t['id'] != '+new'])
        elif self.github.open:
            name, sub = self.github.title(_THEME.vibe)
            painted = False
        adv = text(cr, name, 34, 25, 15, RED, bold=True)
        if sub and painted and not self.panel.open:
            text(cr, sub, 34 + adv + 12, 25, 15, DIM, font='Cormorant Garamond', italic=True)
        elif sub:
            text(cr, '// ' + sub, 34 + adv + 10, 24, 10, DIM, font=FONT)
        n = len(self.items)
        bt = self.buttons()
        if not self.panel.open and not self.github.open:
            text(cr, '%02d/%02d' % (self.index + 1 if n else 0, n), bt['git'][0] - 12, 23, 10, DIM, font=FONT, align='right')
        for key, (bx, by, bw, bh) in bt.items():
            active = (key == 'auto' and self.auto) or (key == 'bg' and self.solid) or (key == 'theme' and self.panel.open) \
                or (key == 'fx' and self.fx) or (key == 'git' and self.github.open)
            state = 'on' if active else ('hover' if self.hover == key else 'idle')
            if key in ('prev', 'next'):
                _KIT.button(cr, bx, by, bw, bh, state=state, icon=key)
            else:
                label = VIBES[_THEME.vibe]['name'] if key == 'mode' else key.upper()
                if key == 'fx' and self.treatment() == 'ascii':
                    label = 'ASCII'
                _KIT.button(cr, bx, by, bw, bh, label, state=state)
        if 'mode' in bt:
            text(cr, 'MODE', bt['mode'][0] - 10, 22, 10, DIM, font=FONT, align='right')
        pat = cairo.LinearGradient(24, 0, W - 24, 0)
        pat.add_color_stop_rgba(0, *RED, 0.8)
        pat.add_color_stop_rgba(1, *TEAL, 0.0)
        cr.set_source(pat)
        cr.rectangle(24, HEADER, W - 48, 1)
        cr.fill()

        ax, ay, aw, ah = self.area
        if self.panel.open:
            self.panel.draw(cr, _THEME.t, self.hover)
            return
        if self.github.open:
            self.github.draw(cr, self.hover, self.kit())
            return
        if t is None:
            t = time.time() - self.t0
        if painted and self.video:
            if self.video.error:
                for i, line in enumerate(wrap(self.video.error, 118)[:8]):
                    text(cr, line, ax, ay + 20 + i * 16, 11, RED, font=FONT)
                return
            frame = self.video.frame(wait)
            if frame is not None and self.fx and self.treatment() == 'ascii':
                if self.typed is None:
                    self.typed = video_canvas.Ascii(self.cols, self.rows)
                self.blit(cr, *self.typed.frame(self.video.data, self.video.sw, self.video.sh, aw, ah))
            elif frame is not None and self.ensure_film():
                try:
                    surface = self.canvas.render(
                        t, {'uAccent': RED, 'uSecondary': TEAL, 'uInk': INK, 'uText': TXT, 'uMuted': DIM, 'uWarn': AMB},
                        1.0 if self.solid else 0.0, self.mouse,    # a clip is opaque: no wallpaper through its shadows
                        frame=(self.video.data, self.video.sw, self.video.sh))
                except Exception as e:
                    traceback.print_exc()
                    self.gl_failed(e)
                    return
                cr.save()
                cr.rectangle(ax, ay, aw, ah)
                cr.clip()
                cr.set_operator(cairo.OPERATOR_SOURCE)
                cr.set_source_surface(surface, ax, ay)
                cr.paint()
                cr.restore()
            elif frame is not None:
                cr.save()
                cr.rectangle(ax, ay, aw, ah)
                cr.clip()
                cr.set_source_surface(frame, ax - (self.video.sw - aw) // 2, ay - (self.video.sh - ah) // 2)
                cr.paint()
                cr.restore()
                rgba(cr, RED, 0.55)                # a thin gilt slip around the picture
                cr.set_line_width(1)
                cr.rectangle(ax + .5, ay + .5, aw - 1, ah - 1)
                cr.stroke()
            return
        if painted:
            if self.shader is None:
                for i, line in enumerate(wrap(self.error or 'no shaders found', 118)[:8]):
                    text(cr, line, ax, ay + 20 + i * 16, 11, RED, font=FONT)
                return
            try:
                surface = self.canvas.render(
                    t, {'uAccent': RED, 'uSecondary': TEAL, 'uInk': INK, 'uText': TXT, 'uMuted': DIM, 'uWarn': AMB},
                    _THEME.alpha(0.90) if self.solid else 0.0, self.mouse)
            except Exception as e:
                traceback.print_exc()
                self.gl_failed(e)
                return
            # Replace, not blend: the shader already carries the panel's own opacity at its edges.
            cr.save()
            cr.rectangle(ax, ay, aw, ah)
            cr.clip()
            cr.set_operator(cairo.OPERATOR_SOURCE)
            cr.set_source_surface(surface, ax, ay)
            cr.paint()
            cr.restore()
            return
        if self.anim is None:
            msg = self.error or 'no animations found in anims/'
            text(cr, msg[:110], ax, ay + 20, 11, RED, font=FONT)
            return
        try:
            chars, colors = self.anim.frame(t)
        except Exception as e:
            self.error = '%s: %s' % (type(e).__name__, e)
            traceback.print_exc()
            self.anim = None
            return
        self.blit(cr, chars, colors)
        ov = getattr(self.anim, 'overlay', None)
        if ov:
            cr.save()
            cr.translate(ax, ay)
            ov(cr, self.cols * self.cw, self.rows * CELL_H, t, self.cw, CELL_H)
            cr.restore()

    def blit(self, cr, chars, colors):
        """chars: (rows, cols) array of 1-char str; colors: (rows, cols) palette indices."""
        ax, ay, _, _ = self.area
        cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(FONT_SIZE)
        colors = np.asarray(colors)
        chars = np.asarray(chars)
        pal = palette()
        for idx in np.unique(colors):
            if idx <= 0 or idx >= len(pal):
                continue
            (c, a) = pal[idx]
            rgba(cr, c, a)
            mask = colors == idx
            layer = np.where(mask, chars, ' ')
            for r in np.nonzero(mask.any(axis=1))[0]:
                row = ''.join(layer[r]).rstrip()
                if not row.strip():
                    continue
                cr.move_to(ax, ay + (r + 1) * CELL_H - 3)
                cr.show_text(row)


class Window(Gtk.Window):
    def __init__(self, host):
        super().__init__(title='nightcity-term')
        self.host = host
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.set_app_paintable(True)
        self.set_decorated(False)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_below(True)
        self.set_accept_focus(False)
        self.stick()
        from nightcity_layout import Shell
        self.shell = Shell(self, 'term')         # placement, scale, minimize, right-click menu
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.POINTER_MOTION_MASK
                        | Gdk.EventMask.LEAVE_NOTIFY_MASK | Gdk.EventMask.SCROLL_MASK)
        self.connect('draw', lambda _w, cr: self.host.draw(cr) or False)
        self.connect('button-press-event', self.on_click)
        self.connect('motion-notify-event', self.on_motion)
        self.connect('leave-notify-event', self.on_leave)
        self.connect('scroll-event', self.on_scroll)
        self.connect('destroy', Gtk.main_quit)
        self.connect('realize', self.on_realize)
        self.timer = 0
        self.rate = 0
        self.pointer = None
        self.schedule()

    def on_realize(self, _w):
        self.host.gdk_window = self.get_window()

    def schedule(self):
        if self.timer:
            self.timer.cancel()
        self.rate = max(16, int(1000 / self.host.fps()))
        from nightcity_layout import Beat
        self.timer = Beat(self.host.fps(), self.tick)   # on the frame grid the other widgets share

    def tick(self):
        if not self.shell.active:                  # covered or minimized: nothing to animate
            return True
        self.host.maybe_auto()
        if self.host.panel.expire():
            self.schedule()
        elif self.rate != max(16, int(1000 / self.host.fps())):
            self.schedule()                        # the picker stopped (or started) gliding
        if self.host.panel.open and self.pointer and self.host.panel.animating():
            self.host.hover = self.host.hit(*self.pointer)   # cards move under a resting pointer
        self.queue_draw()
        return True

    def on_click(self, _w, ev):
        if ev.button != 1:
            return True
        h = self.host.hit(ev.x, ev.y)
        if h == 'theme':
            self.host.panel.toggle()
            self.schedule()
        elif h == 'mode':
            self.host.panel.next_mode()
            self.schedule()
        elif h == 'git':
            self.host.toggle_github()
            self.schedule()
        elif h and h.startswith('gh:'):
            self.host.github.click(h)
        elif h and h.startswith('panel:'):
            self.host.panel.click(h, _THEME.t, ev.x)
            self.schedule()
        elif h in ('prev', 'next'):
            self.host.switch(-1 if h == 'prev' else 1)
            self.schedule()
        elif h == 'auto':
            self.host.auto = not self.host.auto
            self.host.switched_at = time.time()
            self.host.save_state()
        elif h == 'bg':
            self.host.solid = not self.host.solid
            self.host.save_state()
        elif h == 'fx':
            self.host.fx = not self.host.fx
            self.host.film = None                  # recompile, or drop back to the plain clip
            self.host.save_state()
        self.queue_draw()
        return True

    def on_scroll(self, _w, ev):
        step = 0
        if ev.direction == Gdk.ScrollDirection.UP:
            step = -1
        elif ev.direction == Gdk.ScrollDirection.DOWN:
            step = 1
        elif ev.direction == Gdk.ScrollDirection.SMOOTH and abs(ev.delta_y) > 0.5 and not self.host.panel.open:
            step = 1 if ev.delta_y > 0 else -1
        if self.host.panel.open and self.host.panel.nudge(self.host.hover, -1 if ev.direction == Gdk.ScrollDirection.UP
                else 1 if ev.direction == Gdk.ScrollDirection.DOWN else ev.delta_y if ev.direction == Gdk.ScrollDirection.SMOOTH else 0):
            pass                                   # wheel over a brightness slider
        elif self.host.panel.open:
            # One row per wheel notch, stopping at either end; fractional (touchpad) deltas accumulate.
            if ev.direction == Gdk.ScrollDirection.SMOOTH:
                self.host.panel.smooth(ev.delta_y)
            elif step:
                self.host.panel.scroll(step)
            self.pointer = (ev.x, ev.y)
            self.schedule()                        # speed the redraw up while the list glides
        elif step and self.host.github.open:
            self.host.github.scroll(step)          # flips the card between PRs and repos
        elif step:
            self.host.switch(step)
            self.schedule()
        self.queue_draw()
        return True

    def on_motion(self, _w, ev):
        if self.host.panel.open and self.host.panel.drag(ev.x, bool(ev.state & Gdk.ModifierType.BUTTON1_MASK)):
            self.queue_draw()
        h = self.host.hit(ev.x, ev.y)
        self.pointer = (ev.x, ev.y)
        ax, ay, aw, ah = self.host.area
        inside = ax <= ev.x <= ax + aw and ay <= ev.y <= ay + ah
        self.host.mouse = (ev.x - ax, ev.y - ay) if inside else None
        self.host.panel.touch()
        if h != self.host.hover:
            self.host.hover = h
            win = self.get_window()
            if win:
                win.set_cursor(Gdk.Cursor.new_from_name(win.get_display(), 'pointer') if h else None)

    def on_leave(self, *_):
        self.host.hover = None
        self.host.mouse = None
        self.pointer = None



def _gray(cr):
    """PNG renders: greyscale text smoothing (sub-pixel smoothing smears coloured text on a transparent PNG)."""
    fo = cairo.FontOptions()
    fo.set_antialias(cairo.ANTIALIAS_GRAY)
    cr.set_font_options(fo)
    return cr

def main():
    host = Host()
    if '--list' in sys.argv:
        print('grid %dx%d (cell %.2fx%d px)' % (host.cols, host.rows, host.cw, CELL_H))
        for i, c in enumerate(host.classes):
            print(i, c.__module__, getattr(c, 'name', '?'))
        if host.mode != 'ascii':
            print('canvas %dx%d px, vibe %s' % (host.area[2], host.area[3], host.mode))
            for i, path in enumerate(host.items):
                if isinstance(path, type):
                    print(i, path.__module__, getattr(path, 'name', '?'))
                else:
                    print(i, os.path.basename(path), shader_canvas.meta(path)['name'] if path.endswith('.frag') else video_canvas.title(path))
        return
    if len(sys.argv) > 2 and sys.argv[1] == '--render':
        if host.mode != 'ascii':
            keep = shader_canvas.hidden_window()
            host.gdk_window = keep.get_window()
            host.make()
        if '--anim' in sys.argv:
            host.index = int(sys.argv[sys.argv.index('--anim') + 1])
            host.make()
        t = float(sys.argv[sys.argv.index('--t') + 1]) if '--t' in sys.argv else 3.0
        if '--themes' in sys.argv:
            host.panel.toggle()
            time.sleep(4)                     # thumbnails load in a worker thread
            host.hover = 'panel:card:nord'
        if '--github' in sys.argv:
            if not host.github.data.d:
                host.github.data.refresh(wait=True)
            host.github.toggle(True)
            host.github.rewind(t)
            if '--hover' in sys.argv:
                host.hover = 'gh:' + sys.argv[sys.argv.index('--hover') + 1]
                host.draw(cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)), t=t)   # lay out the hit boxes
            if '--tab' in sys.argv:
                host.github.tab = sys.argv[sys.argv.index('--tab') + 1]
        if host.video:
            host.video.seek(t)
        if host.anim and hasattr(host.anim, 'warmup'):
            host.anim.warmup(t)
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        host.draw(_gray(cairo.Context(s)), t=t, wait=5.0)
        s.write_to_png(sys.argv[2])
        return
    Window(host).show_all()
    Gtk.main()



# Shared styling; widgets retain their behavior and reload tokens live.
sys.path.insert(0, os.path.expanduser('~/.local/share/nightcity-theme'))
from nightcity_theme import Theme, VIBES
from theme_panel import ThemePanel
import shader_canvas
import video_canvas
import github_view
_THEME = Theme(globals())
from nightcity_kit import kit as _kit
_KIT = _kit(globals())

if __name__ == '__main__':
    main()

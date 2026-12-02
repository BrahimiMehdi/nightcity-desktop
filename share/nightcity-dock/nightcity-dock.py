#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
nightcity-dock -- "Neon Tabs" dock for Linux Mint Cinnamon (X11 / Muffin)
==========================================================================

A small, self-contained replacement for Plank, drawn entirely with cairo.

Look
  * every app is its own slanted tab (parallelogram, like CSS skewX(-14deg)),
    dark ink fill, 1px translucent teal border, upright 30px icon and a short
    letter-spaced uppercase label (Rajdhani SemiBold).
  * running app  -> 2px teal bar along the top edge of its tab
  * active app   -> dark red fill, solid red border, outer + inner red glow,
                    red top bar, red label
  * hover        -> brighter teal border, tab lifts 2px
  * palette taken from the conky HUD: ink #090a12, red #ff2a4d,
    teal #2de2e6, dim #6b7089, light #e6e9f2

Behaviour
  * pinned apps = Plank launchers in ~/.config/plank/dock1/launchers/*.dockitem
    (sorted by file name); running unpinned apps are appended after a divider.
  * left click : launch / activate most recent window / minimize (or cycle
                 windows when the app has several)
  * middle     : launch a new instance
  * right      : menu (window list, New window, Close all)
  * auto-hide  : hidden by default. Touch the bottom edge of the primary
                 monitor and it slides up (~150ms); hides ~600ms after the
                 pointer leaves. No struts are set, so maximized windows keep
                 the full screen. Not triggered while a fullscreen window is
                 active on that monitor (games, videos).
  * idle cost  : one cheap pointer poll every 80ms; no redraws while hidden.

Usage
  nightcity-dock.py            normal auto-hide mode
  nightcity-dock.py --show     always visible (for previews / debugging)
  nightcity-dock.py --render out.png [--hover N] [--active N]
                               render the dock offscreen to a PNG with alpha
Log: /tmp/nightcity-dock.log
"""

import fcntl
import logging
import math
import os
import re
import shlex
import sys
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Wnck", "3.0")
gi.require_version("PangoCairo", "1.0")
gi.require_version("Pango", "1.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, Gio, GLib, Pango, PangoCairo, Wnck  # noqa: E402
import cairo  # noqa: E402
import warnings  # noqa: E402
warnings.filterwarnings("ignore", category=DeprecationWarning)

# --------------------------------------------------------------------------
# configuration
# --------------------------------------------------------------------------
LAUNCHER_DIR = os.path.expanduser("~/.config/plank/dock1/launchers")
LOG_FILE = "/tmp/nightcity-dock.log"
LOCK_FILE = "/tmp/nightcity-dock.lock"

INK = (0x09 / 255, 0x0a / 255, 0x12 / 255)
RED = (1.0, 0x2a / 255, 0x4d / 255)
TEAL = (0x2d / 255, 0xe2 / 255, 0xe6 / 255)
DIM = (0x6b / 255, 0x70 / 255, 0x89 / 255)
LIGHT = (0xe6 / 255, 0xe9 / 255, 0xf2 / 255)
ACTIVE_FILL = (0x1a / 255, 0x09 / 255, 0x10 / 255)
HOVER_FILL = (0x10 / 255, 0x12 / 255, 0x1f / 255)

TAB_W = 62            # width of the top / bottom edge of a tab
TAB_H = 58
GAP = 6               # horizontal gap between tabs
SKEW = math.tan(math.radians(14))
SLANT = TAB_H * SKEW  # ~14.5px horizontal shift of the top edge
PITCH = TAB_W + GAP
ICON = 30
LABEL_MAX = 8
LABEL_FONT = "Rajdhani SemiBold 9.5"
LABEL_SPACING = 1.3   # px of letter spacing

PAD_TOP = 14          # room for glow / hover lift
PAD_SIDE = 30         # room for glow + "//" end caps
PAD_BOTTOM = 14       # tick rail
SEP_W = 18            # divider between pinned and unpinned apps
EDGE_LIFT = 0         # gap between window bottom and monitor bottom

POLL_MS = 80
HIDE_DELAY = 0.6
ANIM_MS = 150

log = logging.getLogger("nightcity-dock")


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def norm(s):
    return (s or "").strip().lower()


def squash(s):
    """lowercase and drop everything that is not alphanumeric"""
    return re.sub(r"[^a-z0-9]", "", norm(s))


def short_label(name):
    """Turn a desktop Name into a short uppercase tab label (<= 8 chars)."""
    base = re.sub(r"\s*\(.*?\)\s*", " ", name).strip() or name
    if len(base) <= LABEL_MAX:
        return base.upper()
    first = base.split()[0]
    if len(first) >= 3:
        return first[:LABEL_MAX].upper()
    return base[:LABEL_MAX].upper()


def x_time():
    t = Gtk.get_current_event_time()
    if not t:
        try:
            gi.require_version("GdkX11", "3.0")
            from gi.repository import GdkX11
            win = Gdk.get_default_root_window()
            t = GdkX11.x11_get_server_time(win)
        except Exception:
            t = int(time.time() * 1000) & 0xFFFFFFFF
    return t


# --------------------------------------------------------------------------
# model
# --------------------------------------------------------------------------
class App:
    def __init__(self, info=None, path=None, pinned=True):
        self.info = info
        self.path = path
        self.pinned = pinned
        self.xids = []             # X window ids (we don't keep Wnck.Window refs: see windows)
        self.icon = None           # GdkPixbuf at ICON size
        self.launching_until = 0.0
        self.label = ""
        self.name = ""
        self.keys_wmclass = set()
        self.keys_other = set()
        self.unpinned_key = None
        if info is not None:
            self._from_info()

    @property
    def windows(self):
        # Look windows up fresh each time. Holding Wnck.Window objects past a
        # window's close makes Python free them after libwnck already did its
        # cleanup, which crashes the dock (segfault inside libwnck).
        out = []
        for x in self.xids:
            w = Wnck.Window.get(x)
            if w is not None:
                out.append(w)
        return out

    @windows.setter
    def windows(self, ws):
        self.xids = [w.get_xid() for w in ws]

    def _from_info(self):
        info = self.info
        self.name = info.get_name() or info.get_display_name() or "?"
        self.label = short_label(self.name)
        wmc = info.get_startup_wm_class()
        if wmc:
            self.keys_wmclass.add(norm(wmc))
        did = info.get_id() or os.path.basename(self.path or "")
        if did.endswith(".desktop"):
            did = did[:-8]
        self.desktop_id = norm(did)
        self.keys_other.add(norm(did))
        if "." in did:
            self.keys_other.add(norm(did.split(".")[-1]))
        exe = info.get_executable() or ""
        try:
            argv = shlex.split(info.get_commandline() or "")
        except ValueError:
            argv = []
        cands = [exe] + argv[:1]
        for c in cands:
            b = norm(os.path.basename(c))
            if b and b not in ("flatpak", "sh", "env", "bash", "python3"):
                self.keys_other.add(b)
                self.keys_other.add(re.sub(r"(-stable|\.appimage|\.sh)$", "", b))
        # flatpak "run ... <app.id>" -> id
        if "flatpak" in exe:
            for a in argv:
                if a.count(".") >= 2 and not a.startswith("-"):
                    self.keys_other.add(norm(a))
                    self.keys_other.add(norm(a.split(".")[-1]))
        self.keys_other.add(squash(self.name))
        self.keys_other.discard("")

    def gicon(self):
        return self.info.get_icon() if self.info else None


class KeyFileInfo:
    """Minimal stand-in for Gio.DesktopAppInfo for broken .desktop files."""

    def __init__(self, path):
        self.kf = GLib.KeyFile()
        self.kf.load_from_file(path, GLib.KeyFileFlags.NONE)
        self.path = path

    def _get(self, key):
        try:
            return self.kf.get_locale_string("Desktop Entry", key, None)
        except GLib.Error:
            return None

    def get_name(self):
        return self._get("Name") or os.path.basename(self.path)

    get_display_name = get_name

    def get_startup_wm_class(self):
        return self._get("StartupWMClass")

    def get_id(self):
        return os.path.basename(self.path)

    def get_commandline(self):
        return self._get("Exec") or ""

    def get_executable(self):
        try:
            return shlex.split(self.get_commandline())[0]
        except (ValueError, IndexError):
            return ""

    def get_icon(self):
        ic = self._get("Icon")
        if not ic:
            return None
        if ic.startswith("/"):
            return Gio.FileIcon.new(Gio.File.new_for_path(ic))
        return Gio.ThemedIcon.new(ic)

    def get_filename(self):
        return self.path

    def list_actions(self):
        return []


def exec_argv(path, action=None):
    """argv for a desktop entry's Exec (or a desktop action's Exec), no files."""
    kf = GLib.KeyFile()
    kf.load_from_file(path, GLib.KeyFileFlags.NONE)
    group = "Desktop Action %s" % action if action else "Desktop Entry"
    ok, argv = GLib.shell_parse_argv(kf.get_string(group, "Exec"))
    out = []
    for a in argv:
        if a in ("%f", "%F", "%u", "%U", "@@", "@@u", "@@f"):
            continue          # file placeholders / flatpak file-forwarding markers
        if a == "%i":
            try:
                out += ["--icon", kf.get_string("Desktop Entry", "Icon")]
            except GLib.Error:
                pass
            continue
        a = a.replace("%c", kf.get_locale_string("Desktop Entry", "Name", None)).replace("%k", path)
        out.append(re.sub(r"%([a-zA-Z%])", lambda m: "%" if m.group(1) == "%" else "", a))
    try:
        if kf.get_boolean("Desktop Entry", "Terminal"):
            out = ["x-terminal-emulator", "-e"] + out
    except GLib.Error:
        pass
    return out


def spawn_app(app_id, argv):
    """Start argv as its own transient systemd user service.

    The dock itself runs inside a hardened unit (NoNewPrivileges, read-only
    $HOME, no namespaces). Anything forked from it inherits that sandbox, which
    makes Chromium/Electron (SUID sandbox), flatpak (bwrap), AppImages (FUSE)
    and any app that writes to $HOME crash on start. Asking the user manager to
    spawn the app gives it a clean, unsandboxed environment and its own cgroup,
    so restarting the dock no longer kills apps launched from it either.
    """
    safe = re.sub(r"[^A-Za-z0-9_.]", "_", app_id) or "app"
    unit = "app-nightcity-%s-%s.service" % (safe, GLib.uuid_string_random()[:8])
    cmd = ["systemd-run", "--user", "--quiet", "--collect", "--no-block",
           "--slice=app.slice", "--unit=" + unit,
           "--working-directory=" + os.path.expanduser("~"),
           # keep the unit alive while any process of the app remains, even if
           # the launcher process itself exits (wrapper scripts, single-instance
           # hand-offs, gio launch)
           "--property=ExitType=cgroup", "--"] + list(argv)
    proc = Gio.Subprocess.new(cmd, Gio.SubprocessFlags.STDERR_PIPE)

    def done(p, res):
        try:
            ok, _out, err = p.communicate_utf8_finish(res)
            if p.get_exit_status() != 0:
                log.error("spawn %s failed: %s", unit, (err or "").strip())
        except GLib.Error as e:
            log.error("spawn %s failed: %s", unit, e.message)
    proc.communicate_utf8_async(None, None, done)
    return unit


def load_pinned():
    apps = []
    try:
        files = sorted(f for f in os.listdir(LAUNCHER_DIR) if f.endswith(".dockitem"))
    except OSError:
        log.warning("no plank launcher dir %s", LAUNCHER_DIR)
        files = []
    for f in files:
        path = None
        try:
            with open(os.path.join(LAUNCHER_DIR, f)) as fh:
                for line in fh:
                    if line.startswith("Launcher="):
                        uri = line.split("=", 1)[1].strip()
                        path = Gio.File.new_for_uri(uri).get_path() if uri.startswith("file://") else uri
        except OSError as e:
            log.warning("cannot read %s: %s", f, e)
            continue
        if not path or not os.path.exists(path):
            log.warning("launcher %s -> missing %s", f, path)
            continue
        try:
            info = Gio.DesktopAppInfo.new_from_filename(path)
        except TypeError:
            info = None
        if info is None:
            # Gio rejects entries whose Exec binary is missing; keep the tab anyway
            try:
                info = KeyFileInfo(path)
                log.warning("launcher %s: executable missing (%s) -- shown but cannot launch",
                            os.path.basename(path), info.get_commandline())
            except Exception as e:
                log.warning("invalid desktop file %s: %s", path, e)
                continue
        apps.append(App(info, path, True))
    # disambiguate duplicate labels (e.g. "T3 Code" vs "T3 Code (Nightly)")
    seen = {}
    for a in apps:
        seen.setdefault(a.label, []).append(a)
    for lbl, group in seen.items():
        if len(group) < 2:
            continue
        for a in group:
            m = re.search(r"\((.*?)\)", a.name)
            if m:
                a.label = (a.name.split()[0] + " " + m.group(1))[:LABEL_MAX].upper()
    return apps


def load_icon(app, theme, size=ICON):
    pb = None
    gicon = app.gicon()
    try:
        if isinstance(gicon, Gio.FileIcon):
            p = gicon.get_file().get_path()
            pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(p, size, size, True)
        elif gicon is not None:
            # absolute path stored as themed icon name
            names = gicon.get_names() if isinstance(gicon, Gio.ThemedIcon) else []
            if names and names[0].startswith("/") and os.path.exists(names[0]):
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(names[0], size, size, True)
            else:
                ii = theme.lookup_by_gicon(gicon, size, Gtk.IconLookupFlags.FORCE_SIZE)
                if ii:
                    pb = ii.load_icon()
    except Exception as e:
        log.warning("icon load failed for %s: %s", app.name, e)
    if pb is None and app.windows:
        try:
            wp = app.windows[0].get_icon()
            if wp:
                pb = wp.scale_simple(size, size, GdkPixbuf.InterpType.HYPER)
        except Exception:
            pass
    if pb is None:
        try:
            pb = theme.load_icon("application-x-executable", size, Gtk.IconLookupFlags.FORCE_SIZE)
        except Exception:
            pb = None
    if pb is not None and (pb.get_width() != size or pb.get_height() != size):
        w, h = pb.get_width(), pb.get_height()
        s = size / max(w, h)
        pb = pb.scale_simple(max(1, round(w * s)), max(1, round(h * s)), GdkPixbuf.InterpType.HYPER)
    return pb


# --------------------------------------------------------------------------
# window <-> app matching
# --------------------------------------------------------------------------
def window_keys(w):
    inst = norm(w.get_class_instance_name())
    cls = norm(w.get_class_group_name())
    return inst, cls


def match_score(app, inst, cls):
    wm = app.keys_wmclass
    other = app.keys_other
    # browser PWAs (crx_<id> / brave-<id>-Default) only match explicitly
    pwa = inst.startswith("crx_") or re.match(r"^(brave|chrome|chromium)-[a-p]{32}", inst or "")
    if inst and inst in wm:
        return 100
    if pwa:
        if inst and inst in other:
            return 95
        if re.match(r"^crx_", inst) and app.desktop_id and inst[4:] in app.desktop_id:
            return 90
        return 0
    if cls and cls in wm:
        return 90
    if inst in other or cls in other:
        return 80
    for k in (inst, cls):
        if "." in k:
            last = k.split(".")[-1]
            if last in wm:
                return 70
            if last in other:
                return 60
    if squash(inst) in other or squash(cls) in other:
        return 50
    return 0


def window_listable(w):
    try:
        if w.is_skip_tasklist():
            return False
        t = w.get_window_type()
        return t in (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG, Wnck.WindowType.UTILITY)
    except Exception:
        return False


# --------------------------------------------------------------------------
# the dock
# --------------------------------------------------------------------------
class Dock:
    def __init__(self, always_show=False, render_only=False):
        self.always_show = always_show
        self.render_only = render_only
        self.theme = Gtk.IconTheme.get_default()
        self.pinned = load_pinned()
        self.unpinned = []
        self.apps = list(self.pinned)
        for a in self.pinned:
            a.icon = load_icon(a, self.theme)
        log.info("loaded %d pinned launchers", len(self.pinned))
        self.hover = -1
        self.pressed = -1
        self.menu_open = False
        self.progress = 1.0 if always_show else 0.0   # 0 hidden .. 1 shown
        self.target = self.progress
        self.anim_id = 0
        self.pulse_id = 0
        self.last_inside = 0.0
        self.layout_rects = []    # per app: x0 (bottom-left x of tab)
        self.sep_x = None
        self.width = 0
        self.height = PAD_TOP + TAB_H + PAD_BOTTOM
        self.active_app = None

        self.screen = Wnck.Screen.get_default()
        if self.screen is not None:
            self.screen.force_update()
        self.relayout()

        if render_only:
            self.match_windows()
            return

        self.win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.win.set_title("nightcity-dock")
        self.win.set_wmclass("nightcity-dock", "NightcityDock")
        self.win.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.win.set_decorated(False)
        self.win.set_resizable(False)
        self.win.set_skip_taskbar_hint(True)
        self.win.set_skip_pager_hint(True)
        self.win.set_keep_above(True)
        self.win.set_accept_focus(False)
        self.win.set_app_paintable(True)
        self.win.stick()
        visual = self.win.get_screen().get_rgba_visual()
        if visual is not None:
            self.win.set_visual(visual)
        else:
            log.warning("no RGBA visual -- compositor off?")
        self.win.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK |
                            Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK |
                            Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.SCROLL_MASK)
        self.win.connect("draw", self.on_draw)
        self.win.connect("motion-notify-event", self.on_motion)
        self.win.connect("leave-notify-event", self.on_leave)
        self.win.connect("button-press-event", self.on_press)
        self.win.connect("button-release-event", self.on_release)
        self.win.connect("delete-event", lambda *a: True)

        css = Gtk.CssProvider()
        css.load_from_data(MENU_CSS.encode())
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        if self.screen is not None:
            self._watched = set()
            self._rematch_pending = False
            self.screen.connect("window-opened", self.on_window_opened)
            self.screen.connect("window-closed", self.on_window_closed)
            for sig in ("active-window-changed", "application-opened", "application-closed",
                        "class-group-opened", "class-group-closed"):
                self.screen.connect(sig, self.on_wnck_change)
            for w in self.screen.get_windows():
                self.watch_window(w)
        self.theme.connect("changed", self.on_theme_changed)
        Gdk.Screen.get_default().connect("monitors-changed", lambda *a: self.relayout(place=True))
        Gdk.Screen.get_default().connect("size-changed", lambda *a: self.relayout(place=True))

        self._rematch_pending = False
        self.match_windows()
        self.relayout(place=True)
        if self.always_show:
            self.win.show_all()
            self.place()
        GLib.timeout_add(POLL_MS, self.poll)

    # ---------------- geometry ----------------
    def monitor_geom(self):
        d = Gdk.Display.get_default()
        m = d.get_primary_monitor()
        if m is None:
            best = None
            for i in range(d.get_n_monitors()):
                g = d.get_monitor(i).get_geometry()
                if g.width >= g.height and (best is None or g.width * g.height > best.width * best.height):
                    best = g
            return best or d.get_monitor(0).get_geometry()
        return m.get_geometry()

    def relayout(self, place=False):
        xs = []
        x = PAD_SIDE
        self.sep_x = None
        for i, a in enumerate(self.apps):
            if not a.pinned and self.sep_x is None and i > 0:
                self.sep_x = x - GAP + SEP_W / 2
                x += SEP_W
            xs.append(x)
            x += PITCH
        self.layout_rects = xs
        new_w = int(math.ceil(x - GAP + SLANT + PAD_SIDE))
        changed = new_w != self.width
        self.width = new_w
        if getattr(self, "win", None) is not None and (place or changed):
            self.win.set_size_request(self.width, self.height)
            self.win.resize(self.width, self.height)
            self.place()

    def place(self):
        g = self.monitor_geom()
        self.win_x = g.x + (g.width - self.width) // 2
        self.win_y = g.y + g.height - self.height - EDGE_LIFT
        self.mon = g
        self.win.move(self.win_x, self.win_y)

    def tab_index_at(self, x, y):
        lift = 2
        ty0 = PAD_TOP - lift
        ty1 = PAD_TOP + TAB_H
        if y < ty0 or y > ty1 + 4:
            return -1
        yy = min(max(y, PAD_TOP), PAD_TOP + TAB_H)
        skew, _slant, shift = self.lean()
        off = (PAD_TOP + TAB_H - yy) * skew + shift
        for i, bx in enumerate(self.layout_rects):
            # use the parallelogram row plus half the gap on each side
            if bx + off - GAP / 2 <= x < bx + off + TAB_W + GAP / 2:
                return i
        return -1

    # ---------------- windows ----------------
    def watch_window(self, w):
        # Connect once per window. This used to run again on every focus change
        # (active-window-changed passes the previous window), stacking up
        # duplicate handlers on long-lived windows.
        try:
            x = w.get_xid()
            if x in self._watched:
                return
            w.connect("class-changed", self.on_wnck_change)
            w.connect("state-changed", self.on_wnck_change)
            self._watched.add(x)
        except Exception:
            pass

    def on_window_opened(self, screen, w):
        self.watch_window(w)
        self.on_wnck_change(screen)

    def on_window_closed(self, screen, w):
        try:
            self._watched.discard(w.get_xid())
        except Exception:
            pass
        self.on_wnck_change(screen)

    def on_wnck_change(self, screen, *args):
        if not self._rematch_pending:
            self._rematch_pending = True
            GLib.timeout_add(60, self._do_rematch)

    def _do_rematch(self):
        self._rematch_pending = False
        self.match_windows()
        return False

    def match_windows(self):
        for a in self.pinned:
            a.xids = []
        old_unpinned = {a.unpinned_key: a for a in self.unpinned}
        new_unpinned = {}
        if self.screen is None:
            return
        stacked = self.screen.get_windows_stacked() or []
        order = {w.get_xid(): i for i, w in enumerate(stacked)}
        for w in self.screen.get_windows() or []:
            if not window_listable(w):
                continue
            inst, cls = window_keys(w)
            if inst in ("nightcity-dock",) or cls in ("nightcitydock", "conky", "plank"):
                continue
            best, best_s = None, 0
            for a in self.pinned:
                s = match_score(a, inst, cls)
                if s > best_s:
                    best, best_s = a, s
            if best is not None:
                best.xids.append(w.get_xid())
                continue
            key = inst if inst.startswith("crx_") else (cls or inst)
            ua = new_unpinned.get(key)
            if ua is None:
                ua = old_unpinned.get(key) or self.make_unpinned(key, inst, cls, w)
                ua.xids = []
                new_unpinned[key] = ua
            ua.xids.append(w.get_xid())
        for a in list(self.pinned) + list(new_unpinned.values()):
            a.xids.sort(key=lambda x: order.get(x, 0))
        # remember the first-seen order of unpinned apps
        ordered = [a for k, a in old_unpinned.items() if k in new_unpinned]
        ordered += [a for k, a in new_unpinned.items() if k not in old_unpinned]
        self.unpinned = ordered
        self.apps = self.pinned + self.unpinned
        aw = self.screen.get_active_window()
        self.active_app = None
        if aw is not None:
            ax = aw.get_xid()
            for a in self.apps:
                if ax in a.xids:
                    self.active_app = a
                    break
        now = time.time()
        for a in self.apps:
            if a.xids:
                a.launching_until = 0
        self.relayout()
        if not self.render_only:
            if self.hover >= len(self.apps):
                self.hover = -1
            self.redraw()

    def make_unpinned(self, key, inst, cls, w):
        info = None
        for cand in (inst, cls, w.get_class_group_name() or "", w.get_class_instance_name() or ""):
            if not cand:
                continue
            for did in (cand + ".desktop", cand.lower() + ".desktop"):
                try:
                    info = Gio.DesktopAppInfo.new(did)
                except Exception:
                    info = None
                if info:
                    break
            if info:
                break
        a = App(info, None, pinned=False)
        a.unpinned_key = key
        if info is None:
            nm = w.get_class_group_name() or inst or "?"
            a.name = nm
            a.label = short_label(nm)
        a.xids = [w.get_xid()]
        a.icon = load_icon(a, self.theme)
        if info is None:
            try:
                ic = self.theme.lookup_icon(norm(inst) or norm(cls), ICON, Gtk.IconLookupFlags.FORCE_SIZE)
                if ic:
                    a.icon = ic.load_icon()
            except Exception:
                pass
        log.info("unpinned app: %s (%s/%s)", a.name, inst, cls)
        return a

    def on_theme_changed(self, *a):
        for app in self.apps:
            app.icon = load_icon(app, self.theme)
        self.redraw()

    # ---------------- actions ----------------
    def launch(self, app, action=None):
        if app.info is None:
            return
        try:
            path = app.info.get_filename()
            app_id = os.path.basename(path or app.name)
            if app_id.endswith(".desktop"):
                app_id = app_id[:-8]
            if action is None and isinstance(app.info, Gio.DesktopAppInfo):
                # let Gio expand Exec (field codes, Terminal=, DBusActivatable)
                argv = ["gio", "launch", path]
            else:
                argv = exec_argv(path, action)
            unit = spawn_app(app_id, argv)
            app.launching_until = time.time() + 6
            self.start_pulse()
            log.info("launch %s%s -> %s", app.name, " [%s]" % action if action else "", unit)
        except Exception as e:
            log.error("launch %s failed: %s", app.name, e)

    def activate_xid(self, xid):
        w = Wnck.Window.get(xid)
        if w is not None:
            self.activate_window(w)

    def activate_window(self, w):
        ts = x_time()
        try:
            ws = w.get_workspace()
            if ws is not None and ws != self.screen.get_active_workspace():
                ws.activate(ts)
            w.activate(ts)
        except Exception as e:
            log.error("activate failed: %s", e)

    def click(self, app):
        wins = [w for w in app.windows]
        if not wins:
            self.launch(app)
            return
        aw = self.screen.get_active_window()
        if aw in wins and not aw.is_minimized():
            if len(wins) > 1:
                by_id = sorted(wins, key=lambda w: w.get_xid())
                nxt = by_id[(by_id.index(aw) + 1) % len(by_id)]
                self.activate_window(nxt)
            else:
                aw.minimize()
        else:
            # most recently used = top of stacking order, prefer non-minimized
            vis = [w for w in wins if not w.is_minimized()]
            target = (vis or wins)[-1]
            self.activate_window(target)

    def close_all(self, app):
        ts = x_time()
        for w in list(app.windows):
            try:
                w.close(ts)
            except Exception:
                pass

    def show_menu(self, app, event):
        menu = Gtk.Menu()
        menu.get_style_context().add_class("ncdock-menu")
        hdr = Gtk.MenuItem(label=app.name.upper())
        hdr.set_sensitive(False)
        hdr.get_style_context().add_class("ncdock-header")
        menu.append(hdr)
        if app.windows:
            menu.append(Gtk.SeparatorMenuItem())
            aw = self.screen.get_active_window()
            for w in app.windows:
                t = w.get_name() or "window"
                if len(t) > 52:
                    t = t[:50] + "…"
                prefix = "▸ " if w == aw else ("_ " if w.is_minimized() else "  ")
                it = Gtk.MenuItem(label=prefix + t)
                it.connect("activate", lambda _i, x=w.get_xid(): self.activate_xid(x))
                menu.append(it)
        menu.append(Gtk.SeparatorMenuItem())
        if app.info is not None:
            it = Gtk.MenuItem(label="New window")
            it.connect("activate", lambda _i: self.launch(app))
            menu.append(it)
            # desktop actions (e.g. "New Incognito Window")
            try:
                for act in app.info.list_actions()[:6]:
                    lbl = app.info.get_action_name(act)
                    ai = Gtk.MenuItem(label=lbl)
                    ai.connect("activate", lambda _i, a=act: self.launch(app, a))
                    menu.append(ai)
            except Exception:
                pass
        if app.windows:
            it = Gtk.MenuItem(label="Close all" if len(app.windows) > 1 else "Close")
            it.connect("activate", lambda _i: self.close_all(app))
            it.get_style_context().add_class("ncdock-danger")
            menu.append(it)
        menu.show_all()
        self.menu_open = True

        def done(*_):
            self.menu_open = False
            self.last_inside = time.time()
        menu.connect("deactivate", done)
        menu.attach_to_widget(self.win, None)
        menu.popup_at_pointer(event)
        self._menu = menu

    # ---------------- events ----------------
    def on_motion(self, w, ev):
        i = self.tab_index_at(ev.x, ev.y)
        if i != self.hover:
            self.hover = i
            self.redraw()
        self.last_inside = time.time()
        return False

    def on_leave(self, w, ev):
        if ev.detail == Gdk.NotifyType.INFERIOR:
            return False
        if self.hover != -1:
            self.hover = -1
            self.redraw()
        return False

    def on_press(self, w, ev):
        if ev.type != Gdk.EventType.BUTTON_PRESS:
            return True
        i = self.tab_index_at(ev.x, ev.y)
        if i < 0:
            return False
        app = self.apps[i]
        if ev.button == 3:
            self.show_menu(app, ev)
            return True
        self.pressed = i
        return True

    def on_release(self, w, ev):
        i = self.tab_index_at(ev.x, ev.y)
        p, self.pressed = self.pressed, -1
        if i < 0 or i != p:
            return False
        app = self.apps[i]
        if ev.button == 1:
            self.click(app)
        elif ev.button == 2:
            self.launch(app)
        return True

    # ---------------- auto-hide ----------------
    def poll(self):
        if self.always_show:
            return True
        try:
            seat = Gdk.Display.get_default().get_default_seat()
            _scr, px, py = seat.get_pointer().get_position()
        except Exception:
            return True
        g = getattr(self, "mon", None) or self.monitor_geom()
        now = time.time()
        if self.target == 0.0:
            at_edge = (g.x <= px < g.x + g.width) and py >= g.y + g.height - 2
            if at_edge and not self.fullscreen_active(g):
                self.slide(1.0)
                self.last_inside = now
        else:
            inside = (self.win_x <= px < self.win_x + self.width and
                      self.win_y + PAD_TOP - 6 <= py < self.win_y + self.height + 2)
            if inside or self.menu_open:
                self.last_inside = now
            elif now - self.last_inside > HIDE_DELAY:
                self.slide(0.0)
        return True

    def fullscreen_active(self, g):
        if self.screen is None:
            return False
        aw = self.screen.get_active_window()
        if aw is None:
            return False
        try:
            if not aw.is_fullscreen():
                return False
            x, y, w, h = aw.get_geometry()
            cx, cy = x + w // 2, y + h // 2
            return g.x <= cx < g.x + g.width and g.y <= cy < g.y + g.height
        except Exception:
            return False

    def slide(self, target):
        if target == self.target:
            return
        self.target = target
        if target > 0:
            self.match_windows()
            self.place()
            self.win.show_all()
            self.place()
        self.anim_start = time.time()
        self.anim_from = self.progress
        if not self.anim_id:
            self.anim_id = GLib.timeout_add(14, self.anim_step)

    def anim_step(self):
        t = min(1.0, (time.time() - self.anim_start) / (ANIM_MS / 1000))
        e = 1 - (1 - t) ** 3   # ease-out cubic
        self.progress = self.anim_from + (self.target - self.anim_from) * e
        self.redraw()
        if t >= 1.0:
            self.progress = self.target
            self.anim_id = 0
            if self.target == 0.0:
                self.hover = -1
                self.win.hide()
            return False
        return True

    def start_pulse(self):
        if not self.pulse_id:
            self.pulse_id = GLib.timeout_add(40, self.pulse_step)

    def pulse_step(self):
        now = time.time()
        if not any(a.launching_until > now for a in self.apps):
            self.pulse_id = 0
            self.redraw()
            return False
        self.redraw()
        return True

    def redraw(self):
        if not self.render_only and self.win.get_visible():
            self.win.queue_draw()

    # ---------------- drawing ----------------
    def on_draw(self, widget, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        off = (1 - self.progress) * (self.height + 4)
        if off >= self.height:
            return True
        cr.translate(0, round(off))
        self.paint(cr)
        return True

    def upright(self):
        """Round and square presets use upright tabs; only the cut style is slanted."""
        return bool(_THEME.t and _THEME.t["corners"] != "cut")

    def lean(self):
        """(skew, slant, shift): upright tabs sit centred in the slanted tab's footprint."""
        return (0.0, 0.0, SLANT / 2) if self.upright() else (SKEW, SLANT, 0.0)

    def tab_path(self, cr, bx, by):
        """parallelogram with bottom-left corner at (bx, by)."""
        if self.upright():
            return _THEME.path(cr, bx, by - TAB_H, TAB_W, TAB_H, 0)
        cr.new_path()
        cr.move_to(bx, by)
        cr.line_to(bx + TAB_W, by)
        cr.line_to(bx + TAB_W + SLANT, by - TAB_H)
        cr.line_to(bx + SLANT, by - TAB_H)
        cr.close_path()

    def paint(self, cr):
        base_y = PAD_TOP + TAB_H
        now = time.time()
        aw = self.screen.get_active_window() if self.screen else None

        # ---- rail with tick marks under the row
        skew, _slant, shift = self.lean()
        if self.layout_rects:
            x0 = self.layout_rects[0] - 4 + shift
            x1 = self.layout_rects[-1] + TAB_W + 4 + shift
            ry = base_y + 6.5
            cr.set_line_width(1)
            cr.set_source_rgba(*TEAL, 0.16)
            cr.move_to(x0, ry)
            cr.line_to(x1, ry)
            cr.stroke()
            for i, bx in enumerate(self.layout_rects):
                a = self.apps[i]
                cx = round(bx + shift + TAB_W / 2) + 0.5
                if a is self.active_app:
                    cr.set_source_rgba(*RED, 0.95)
                    cr.rectangle(round(bx + shift + TAB_W / 2) - 6, ry - 1.5, 12, 2)
                    cr.fill()
                    continue
                cr.set_source_rgba(*TEAL, 0.45 if a.xids else 0.22)
                cr.move_to(cx, ry - 0.5)
                cr.line_to(cx, ry + 3)
                cr.stroke()
            # "//" end caps
            self.end_cap(cr, x0 - 18, base_y, RED, 0.85)
            self.end_cap(cr, x1 + 8, base_y, TEAL, 0.55)

        # ---- divider before unpinned apps
        if self.sep_x is not None:
            sx = self.sep_x + shift
            cr.set_line_width(1)
            cr.set_source_rgba(*TEAL, 0.35)
            cr.move_to(sx, base_y - 8)
            cr.line_to(sx + (TAB_H - 16) * skew, base_y - TAB_H + 8)
            cr.stroke()

        # ---- tabs (active one painted last so its glow sits on top)
        order = list(range(len(self.apps)))
        act_i = self.apps.index(self.active_app) if self.active_app in self.apps else -1
        if act_i >= 0:
            order.remove(act_i)
            order.append(act_i)
        for i in order:
            a = self.apps[i]
            bx = self.layout_rects[i]
            active = a is self.active_app
            running = bool(a.xids)
            hover = i == self.hover
            lift = 2 if hover else 0
            by = base_y - lift
            launching = a.launching_until > now
            self.paint_tab(cr, a, bx, by, active, running, hover, launching, now)

    def end_cap(self, cr, x, by, color, alpha):
        cr.set_line_width(1.6)
        cr.set_source_rgba(*color, alpha)
        h = 12
        for k in (0, 5):
            cr.move_to(x + k, by - TAB_H / 2 + h / 2)
            cr.line_to(x + k + h * SKEW * 1.6, by - TAB_H / 2 - h / 2)
        cr.stroke()

    def paint_tab(self, cr, a, bx, by, active, running, hover, launching, now):
        skew, slant, shift = self.lean()
        bx += shift
        # outer glow for the active tab: expanding translucent strokes
        if active:
            cr.save()
            cr.set_line_join(cairo.LINE_JOIN_MITER)
            for k, alpha in ((18, 0.03), (14, 0.045), (10, 0.07), (7, 0.10), (4, 0.18)):
                self.tab_path(cr, bx + 0.5, by + 0.5)
                cr.set_source_rgba(*RED, alpha)
                cr.set_line_width(k)
                cr.stroke()
            cr.restore()

        # fill
        self.tab_path(cr, bx + 0.5, by + 0.5)
        if active:
            cr.set_source_rgba(*ACTIVE_FILL, _THEME.alpha(0.96))
        elif hover:
            cr.set_source_rgba(*HOVER_FILL, _THEME.alpha(0.95))
        else:
            cr.set_source_rgba(*INK, _THEME.alpha(0.92))
        cr.fill_preserve()

        # subtle vertical sheen
        grad = cairo.LinearGradient(0, by - TAB_H, 0, by)
        if active:
            grad.add_color_stop_rgba(0, *RED, 0.10)
            grad.add_color_stop_rgba(0.6, *RED, 0.0)
        else:
            grad.add_color_stop_rgba(0, *TEAL, 0.06 if hover else 0.035)
            grad.add_color_stop_rgba(0.7, *TEAL, 0.0)
        cr.set_source(grad)
        cr.fill()

        # inner glow (active)
        if active:
            cr.save()
            self.tab_path(cr, bx + 0.5, by + 0.5)
            cr.clip()
            for k, alpha in ((10, 0.06), (6, 0.08), (3, 0.12)):
                self.tab_path(cr, bx + 0.5, by + 0.5)
                cr.set_source_rgba(*RED, alpha)
                cr.set_line_width(k)
                cr.stroke()
            cr.restore()

        # border
        self.tab_path(cr, bx + 0.5, by + 0.5)
        cr.set_line_width(1)
        cr.set_line_join(cairo.LINE_JOIN_MITER)
        if active:
            cr.set_source_rgba(*RED, 1.0)
        elif launching:
            pulse = 0.35 + 0.45 * (0.5 + 0.5 * math.sin(now * 9))
            cr.set_source_rgba(*TEAL, pulse)
        elif hover:
            cr.set_source_rgba(*TEAL, 0.80)
        else:
            cr.set_source_rgba(*TEAL, 0.33)
        cr.stroke()

        # running / active top bar (2px, inside the top edge)
        if running or active:
            top = by - TAB_H
            inset = 3
            if _THEME.t and _THEME.t["corners"] == "round":
                inset = max(3, min(_THEME.t["radius"], TAB_W / 2 - 8))   # stay on the straight edge, keep 16px of bar
            cr.new_path()
            x_l = bx + slant - 2 * skew + inset
            cr.move_to(x_l, top + 1)
            cr.line_to(bx + slant + TAB_W - inset, top + 1)
            cr.line_to(bx + slant + TAB_W - inset - 2 * skew, top + 3)
            cr.line_to(x_l - 2 * skew, top + 3)
            cr.close_path()
            cr.set_source_rgba(*(RED if active else TEAL), 1.0)
            cr.fill()
            # several windows: small notch marks on the right of the bar
            n = min(len(a.xids), 4)
            if n > 1:
                cr.set_source_rgba(*(RED if active else TEAL), 0.9)
                for k in range(n):
                    xx = bx + slant + TAB_W - 3 - inset - k * 4 - 6 * skew
                    cr.rectangle(round(xx), top + 5, 2, 2)
                cr.fill()

        # icon (upright), centred on the tab's axis at icon height
        icon_cy = by - TAB_H + 6 + ICON / 2
        axis_x = bx + TAB_W / 2 + (by - icon_cy) * skew
        if a.icon is not None:
            iw, ih = a.icon.get_width(), a.icon.get_height()
            ix = round(axis_x - iw / 2)
            iy = round(icon_cy - ih / 2)
            Gdk.cairo_set_source_pixbuf(cr, a.icon, ix, iy)
            if not running and not active and not hover:
                cr.paint_with_alpha(0.86)
            else:
                cr.paint()

        # label
        # fit the label inside the tab: tighten letter spacing, then size
        max_w = TAB_W - 12
        for size, spacing in ((9.5, LABEL_SPACING), (9.5, 0.8), (9.0, 0.5), (8.5, 0.3), (8.0, 0.0)):
            layout = PangoCairo.create_layout(cr)
            layout.set_font_description(Pango.FontDescription.from_string("%s SemiBold %s" % _THEME.face("Rajdhani", size)))
            attrs = Pango.AttrList()
            attrs.insert(Pango.attr_letter_spacing_new(int(spacing * Pango.SCALE)))
            layout.set_attributes(attrs)
            layout.set_text(a.label, -1)
            _ink, logical = layout.get_pixel_extents()
            tw = logical.width - spacing   # drop trailing spacing
            if tw <= max_w:
                break
        label_cy = by - 9
        # keep text centred on the slanted axis at its own height
        lx = round(bx + TAB_W / 2 + (by - label_cy) * skew - tw / 2)
        ly = round(label_cy - logical.height / 2)
        if active:
            cr.set_source_rgba(*RED, 1.0)
        elif hover:
            cr.set_source_rgba(*LIGHT, 0.95)
        elif running:
            cr.set_source_rgba(*LIGHT, 0.62)
        else:
            cr.set_source_rgba(*DIM, 1.0)
        cr.move_to(lx, ly)
        PangoCairo.show_layout(cr, layout)

    # ---------------- offscreen render ----------------
    def render_png(self, path, hover=-1):
        self.hover = hover
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, self.width, self.height)
        cr = cairo.Context(surf)
        fo = cairo.FontOptions()
        fo.set_antialias(cairo.ANTIALIAS_GRAY)
        fo.set_hint_style(cairo.HINT_STYLE_SLIGHT)
        cr.set_font_options(fo)
        self.paint(cr)
        surf.write_to_png(path)


MENU_CSS = """
menu.ncdock-menu, .ncdock-menu {
  background-color: rgba(9, 10, 18, 0.96);
  border: 1px solid rgba(45, 226, 230, 0.45);
  border-radius: 0;
  padding: 4px 0;
  font-family: "Rajdhani"; font-weight: 600; font-size: 11pt;
}
.ncdock-menu menuitem {
  color: #e6e9f2; padding: 4px 16px; border-radius: 0;
  background: transparent;
}
.ncdock-menu menuitem label { color: #e6e9f2; }
.ncdock-menu menuitem:hover { background-color: rgba(45, 226, 230, 0.14); }
.ncdock-menu menuitem:hover label { color: #2de2e6; }
.ncdock-menu menuitem.ncdock-header label { color: #ff2a4d; letter-spacing: 2px; }
.ncdock-menu menuitem.ncdock-danger:hover { background-color: rgba(255, 42, 77, 0.18); }
.ncdock-menu menuitem.ncdock-danger:hover label { color: #ff2a4d; }
.ncdock-menu separator { background-color: rgba(45, 226, 230, 0.18); min-height: 1px; margin: 3px 8px; }
"""


def setup_logging():
    h = logging.FileHandler(LOG_FILE, mode="a")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)

    def hook(t, v, tb):
        log.error("uncaught", exc_info=(t, v, tb))
    sys.excepthook = hook


def main():
    args = sys.argv[1:]
    setup_logging()
    Wnck.set_client_type(Wnck.ClientType.PAGER)

    if "--render" in args:
        out = args[args.index("--render") + 1]
        hover = int(args[args.index("--hover") + 1]) if "--hover" in args else -1
        d = Dock(render_only=True)
        if "--active" in args:
            d.active_app = d.apps[int(args[args.index("--active") + 1])]
        d.render_png(out, hover)
        print(out, d.width, d.height)
        return

    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log.warning("another nightcity-dock is running; exiting")
        return
    show = "--show" in args or os.environ.get("NCDOCK_SHOW") == "1"
    log.info("starting nightcity-dock (show=%s) pid=%d", show, os.getpid())
    Dock(always_show=show)
    Gtk.main()



# Shared styling; widgets retain their behavior and reload tokens live.
sys.path.insert(0, os.path.expanduser('~/.local/share/nightcity-theme'))
from nightcity_theme import Theme
_THEME = Theme(globals())

if __name__ == "__main__":
    main()

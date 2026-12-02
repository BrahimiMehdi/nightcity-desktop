#!/usr/bin/python3
"""Night City widgets: turn them on/off, minimize, resize, move to another monitor.

  widgets.py                     list widgets and where they sit now
  widgets.py on|off ID           enable / disable a widget (its service starts / stops)
  widgets.py min|restore ID|all  minimize to a small pill / bring back
  widgets.py scale ID 0.9        size (0.5-2; also right-click > Size, or Ctrl+scroll)
  widgets.py monitor NAME|other  which output carries them
  widgets.py order a,b,c         reading order of the flow
  widgets.py reset               every widget back to 100%, restored
  widgets.py check ID            exit 0 if the widget's process should run (systemd ExecCondition)
  widgets.py daemon              keep conky widgets placed, services in step, pills for minimized conky

Everything lives in ~/.config/nightcity/widgets.json; editing it by hand works too.
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nightcity_layout import ALL, ATTACHED, CACHE, CONFIG, WIDGETS, compute, load, save, wants_running  # noqa: E402


def lua(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, dict):
        return '{' + ', '.join('%s = %s' % (k, lua(x)) for k, x in v.items()) + '}'
    return json.dumps(str(v))


def write_state(places):
    """layout.json for scripts, layout.lua for conky (positions relative to the monitor)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    rel = {wid: {'x': p['x'] - p['mx'], 'y': p['y'] - p['my'], 'head': p['head'], 'scale': p['scale'],
                 'minimized': p['minimized']} for wid, p in places.items()}
    for name, text in (('layout.json', json.dumps(places, indent=1) + '\n'),
                       ('layout.lua', '-- written by widgets.py; do not edit\nreturn {\n' +
                        ''.join('  %s = %s,\n' % (wid, lua(v)) for wid, v in rel.items()) + '}\n')):
        tmp = CACHE / ('.' + name)
        tmp.write_text(text)
        os.replace(tmp, CACHE / name)


def systemctl(*args):
    return subprocess.run(['systemctl', '--user', *args], capture_output=True, text=True, timeout=20)


def daemon():
    import gi
    gi.require_version('Gtk', '3.0')
    gi.require_version('Gdk', '3.0')
    from gi.repository import Gdk, GLib, Gtk
    from nightcity_layout import Shell

    # pills for conky widgets while they are minimized (conky cannot draw one itself)
    pills = {}
    for wid, meta in WIDGETS.items():
        if meta['kind'] != 'conky':
            continue
        w = Gtk.Window(title='nightcity-pill-' + wid)
        visual = w.get_screen().get_rgba_visual()
        if visual:
            w.set_visual(visual)
        w.set_app_paintable(True)
        w.set_decorated(False)
        w.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        w.set_skip_taskbar_hint(True)
        w.set_skip_pager_hint(True)
        w.set_keep_below(True)
        w.set_accept_focus(False)
        w.stick()
        pills[wid] = Shell(w, wid, proxy=True)

    try:      # what conky was last started with, so a daemon restart does not restart conky
        last = json.loads((CACHE / 'layout.json').read_text())
    except (OSError, ValueError):
        last = None                              # never placed: conky restarts once to pick it up
    state = {'places': None, 'stamp': None, 'last': last}

    def sync(force=False):
        try:
            stamp = CONFIG.stat().st_mtime_ns
        except OSError:
            stamp = None
        cfg = load()
        places = compute(cfg)
        if not force and stamp == state['stamp'] and places == state['places']:
            return True
        old = state['places'] if state['places'] is not None else state['last']
        state['stamp'], state['places'] = stamp, places
        write_state(places)
        for wid, meta in ALL.items():
            run = wants_running(wid, cfg)
            active = systemctl('is-active', meta['unit']).stdout.strip() in ('active', 'activating')
            if run and not active:
                systemctl('start', meta['unit'])
            elif not run and active:
                systemctl('stop', meta['unit'])
            elif run and meta['kind'] == 'conky' and (old is None or old.get(wid) != places.get(wid)):
                systemctl('restart', meta['unit'])   # conky reads its spot at start
        for shell in pills.values():
            shell.apply(True)
        return True

    screen = Gdk.Screen.get_default()
    screen.connect('monitors-changed', lambda *_: GLib.timeout_add(600, lambda: sync(True) and False))
    sync(True)
    GLib.timeout_add(1000, sync)
    Gtk.main()


def show():
    cfg = load()
    try:
        places = compute(cfg)
    except Exception:
        places = {}
    print('monitor: %s' % cfg['monitor'])
    for wid, meta in ALL.items():
        e, p = cfg['widgets'][wid], places.get(wid)
        where = ('%5d,%-5d %4dx%-4d @%d%%' % (p['x'], p['y'], p['w'], p['h'], round(p['scale'] * 100))) if p else '-'
        state = 'off' if not e['enabled'] else 'minimized' if e['minimized'] else 'on'
        print('%-9s %-10s scale %3d%%  %s' % (wid, state, round(e['scale'] * 100), where))


def main():
    a = sys.argv[1:]
    cmd = a[0] if a else 'list'
    ids = lambda s: list(WIDGETS) if s == 'all' else [s]
    if cmd == 'check':
        sys.exit(0 if a[1] in ALL and wants_running(a[1]) else 1)
    if cmd == 'daemon':
        return daemon()
    if cmd == 'list':
        return show()
    cfg = load()
    if cmd in ('on', 'off', 'min', 'restore', 'scale'):
        if len(a) < 2 or (a[1] != 'all' and a[1] not in ALL):
            sys.exit('Unknown widget. One of: ' + ', '.join(ALL) + (', all' if cmd in ('min', 'restore') else ''))
        for wid in ids(a[1]):
            e = cfg['widgets'][wid]
            if cmd == 'on':
                e['enabled'] = True
            elif cmd == 'off':
                e['enabled'] = False
            elif cmd == 'min':
                e['minimized'] = True
            elif cmd == 'restore':
                e['minimized'] = False
            else:
                e['scale'] = round(min(2.0, max(.5, float(a[2]))), 2)
    elif cmd == 'monitor':
        if a[1] == 'other':
            import gi
            gi.require_version('Gdk', '3.0')
            from nightcity_layout import monitors, pick
            mons = monitors()
            cur = pick(cfg, mons)['name']
            others = [m['name'] for m in mons if m['name'] != cur]
            if not others:
                sys.exit('Only one monitor connected.')
            cfg['monitor'] = others[0]
        else:
            cfg['monitor'] = a[1]
    elif cmd == 'order':
        cfg['order'] = [w for w in a[1].split(',') if w in WIDGETS]
    elif cmd == 'reset':
        for e in cfg['widgets'].values():
            e.update(scale=1.0, minimized=False)
    else:
        sys.exit(__doc__)
    save(cfg)
    show()


if __name__ == '__main__':
    main()

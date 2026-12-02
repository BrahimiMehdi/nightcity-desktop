"""Monitor backlight over DDC/CI (ddcutil), for the theme panel's brightness sliders.

Each monitor gets one worker thread. A slider drag only records the newest wanted value;
the worker sends whatever is newest when the previous write finishes (~0.5 s per write),
so dragging never queues up dozens of slow i2c writes.

CLI:  python3 brightness.py            list monitors and their brightness
      python3 brightness.py main 40    set one monitor (main / side / all)
"""
import re
import shutil
import subprocess
import sys
import threading

# DRM connector -> short label shown in the panel. Unknown connectors use their own name.
LABELS = {}                      # connector -> short label, e.g. {'DP-2': 'MAIN'}; default: the connector name
ORDER = ('MAIN', 'SIDE')


def run(*args, timeout=10):
    return subprocess.run(['ddcutil', *args], capture_output=True, text=True, timeout=timeout)


class Monitor:
    def __init__(self, label, bus):
        self.label, self.bus = label, bus
        self.value = None              # last known brightness, 0-100
        self.wanted = None             # newest value asked for, not sent yet
        self.error = None
        self.wake = threading.Event()
        threading.Thread(target=self.loop, daemon=True).start()

    def read(self):
        try:
            r = run('--bus', str(self.bus), 'getvcp', '10', '--brief')
            m = re.search(r'VCP 10 C (\d+) (\d+)', r.stdout)
            if not m:
                raise RuntimeError((r.stderr or r.stdout).strip() or 'no reply')
            self.value = round(int(m.group(1)) * 100 / max(1, int(m.group(2))))
            self.error = None
        except (OSError, subprocess.SubprocessError, RuntimeError) as e:
            self.error = str(e)[:60]

    def set(self, value):
        self.value = self.wanted = max(0, min(100, int(round(value))))
        self.wake.set()

    def loop(self):
        self.read()
        while True:
            self.wake.wait()
            self.wake.clear()
            value, self.wanted = self.wanted, None
            if value is None:
                continue
            try:
                r = run('--bus', str(self.bus), 'setvcp', '10', str(value), '--noverify')
                self.error = None if r.returncode == 0 else (r.stderr.strip() or 'write failed')[:60]
            except (OSError, subprocess.SubprocessError) as e:
                self.error = str(e)[:60]


_monitors = None
_lock = threading.Lock()


def detect():
    """[(label, bus)] in panel order; empty when ddcutil is missing or sees no DDC monitor."""
    if not shutil.which('ddcutil'):
        return []
    try:
        out = run('detect', '--brief', timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for block in out.split('\n\n'):
        bus = re.search(r'/dev/i2c-(\d+)', block)
        conn = re.search(r'DRM connector:\s+card\d+-(\S+)', block)
        if bus and block.lstrip().startswith('Display'):
            name = conn.group(1) if conn else 'i2c-' + bus.group(1)
            found.append((LABELS.get(name, name.upper()), int(bus.group(1))))
    return sorted(found, key=lambda m: ORDER.index(m[0]) if m[0] in ORDER else len(ORDER))


def monitors(block=False):
    """The DDC monitors, detected once per process in the background (detection takes ~1 s).
    Returns [] until detection finishes unless `block` is set."""
    global _monitors
    with _lock:
        if _monitors is None:
            _monitors = []
            def start():
                global _monitors
                _monitors = [Monitor(label, bus) for label, bus in detect()]
            t = threading.Thread(target=start, daemon=True)
            t.start()
            if block:
                t.join()
    return _monitors


def main():
    mons = monitors(block=True)
    if not mons:
        sys.exit('No DDC/CI monitor found (is ddcutil installed and DDC/CI on in the monitor menu?)')
    if len(sys.argv) == 1:
        for m in mons:
            m.read()
            print('%-5s bus %-2d %s' % (m.label, m.bus, m.error or '%d%%' % m.value))
        return
    which, value = sys.argv[1].upper(), int(sys.argv[2])
    for m in mons:
        if which in ('ALL', m.label):
            r = run('--bus', str(m.bus), 'setvcp', '10', str(max(0, min(100, value))))
            print(m.label, 'ok' if r.returncode == 0 else r.stderr.strip())


if __name__ == '__main__':
    main()

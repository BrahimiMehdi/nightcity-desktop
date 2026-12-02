#!/usr/bin/env python3
# usage: weather.py temp|cond|city|icon — wttr.in, cached 15 min
import os, sys, time, subprocess
C = '/tmp/conky-cyber-weather'
if not os.path.exists(C) or time.time() - os.path.getmtime(C) > 900:
    try:
        r = subprocess.run(['curl', '-s', '-m', '8', 'wttr.in/?format=%t|%C|%l|%x'],
                           capture_output=True, text=True).stdout.strip()
        if r.count('|') == 3 and 'unknown' not in r.lower():
            open(C, 'w').write(r)
    except Exception:
        pass
try:
    t, c, l, x = open(C).read().strip().split('|')
except Exception:
    t, c, l, x = '--', 'no data', '', '?'
# nerd-font weather glyphs
icons = {'o': '', 'm': '', 'mm': '', 'mmm': '', '=': '',
         '/': '', '.': '', '//': '', '///': '', 'x': '',
         '*': '', '**': '', '*/*': '', '/!/': '', '!/': '', '*!*': ''}
arg = sys.argv[1] if len(sys.argv) > 1 else 'temp'
# remote text: keep it printable and free of conky markup characters
clean = lambda x: ''.join(ch for ch in x if ch.isprintable() and ch not in '${}\\')[:40]
t, c, l = clean(t), clean(c), clean(l)
print({'temp': t.lstrip('+'), 'cond': c[:26], 'city': l.split(',')[0].upper(),
       'icon': icons.get(x, '')}[arg])

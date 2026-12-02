#!/usr/bin/env python3
# Month grid for conky (execpi): today highlighted in red brackets.
import calendar, datetime, json, os, sys
t = datetime.date.today()
try:      # widgets.py daemon writes the calendar's scale
    S = json.load(open(os.path.expanduser('~/.cache/nightcity/layout.json')))['calendar']['scale']
except Exception:
    S = 1
z = lambda n: max(1, round(n * S))
# The month title follows the active preset's vibe typeface, like the HUD does.
face, size = 'Rajdhani', 15
try:
    sys.path.insert(0, os.path.expanduser('~/.local/share/nightcity-theme'))
    from nightcity_theme import ROOT, VIBES, vibe_of
    name, _, factor = VIBES[vibe_of(json.loads((ROOT / 'theme.json').read_text()))]['fonts'].get(face, (face, 1, 1))
    face, size = name, round(size * factor)
except Exception:
    pass
print('${color2}${font %s:bold:size=%d}' % (face, z(size)) + t.strftime('%B %Y').upper() + '${font}')
print('${voffset %d}${color3}${font JetBrainsMono Nerd Font:bold:size=%d} MO' % (z(4), z(10)) + '  TU  WE  TH  FR  SA  SU${font}')
for week in calendar.Calendar(0).monthdayscalendar(t.year, t.month):
    row = ''
    for d in week:
        if d == 0: row += '    '
        elif d == t.day: row += '${color1}[%2d]${color}' % d
        else: row += ' %2d ' % d
    print('${color}${font JetBrainsMono Nerd Font:size=%d}' % z(10) + row + '${font}')

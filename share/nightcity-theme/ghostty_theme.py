"""Ghostty colours and shaders that follow the Night City presets.

Writes ~/.config/ghostty/nightcity.conf (included from Ghostty's main config)
from the active preset, then sends SIGUSR2 so open Ghostty windows reload.
The shaders read their colours from Ghostty's own uniforms (cursor = accent,
background, foreground), so only this file changes on a theme switch; the
vibe picks which background shader runs.

Also writes every preset to ~/.config/ghostty/themes/nightcity-<id> so they
show up in `ghostty +list-themes`.

Run by nightcity-ghostty.path whenever theme.json changes.
"""
import colorsys
import json
import os
from pathlib import Path
import subprocess
import tempfile

from nightcity_theme import ROOT, rgb, validate, vibe_of

GHOSTTY = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'ghostty'
OUT = GHOSTTY / 'nightcity.conf'
SHADERS = GHOSTTY / 'shaders'

# Background shader per vibe. Neon: bloom, scanlines and a sweeping scan beam.
# Gilt: warm candle-lit vignette, soft glow and film grain.
VIBE_SHADER = {'nightcity': 'nightcity-neon.glsl', 'clair-obscur': 'nightcity-gilt.glsl'}
CURSOR_SHADER = 'nightcity-cursor.glsl'

# ANSI hues: red, green, yellow, blue, magenta, cyan (degrees).
HUES = {1: 0, 2: 125, 3: 45, 4: 220, 5: 300, 6: 185}


def _hex(c):
    return '#%02x%02x%02x' % tuple(round(min(1, max(0, v)) * 255) for v in c)


def _mix(a, b, amount):
    return tuple(x + (y - x) * amount for x, y in zip(a, b))


def _lum(c):
    return sum(w * (v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4)
               for w, v in zip((.2126, .7152, .0722), c))


def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def _readable(c, bg, target):
    """Push c toward white (dark bg) or black (light bg) until it clears `target` contrast."""
    ink = (1, 1, 1) if _lum(bg) < .18 else (0, 0, 0)
    for step in range(21):
        out = _mix(c, ink, step * .04)
        if _contrast(out, bg) >= target:
            return out
    return out


def _hue_gap(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def palette(t):
    """16 ANSI colours that keep their meaning (red is still red) but wear the preset."""
    bg, fg = rgb(t['background']), rgb(t['text'])
    picks = [rgb(t[k]) for k in ('accent', 'secondary', 'warning')]
    hls = [colorsys.rgb_to_hls(*c) for c in picks[:2]]
    light = min(.74, max(.62, sum(h[1] for h in hls) / 2))
    sat = min(.85, max(.5, sum(h[2] for h in hls) / 2))
    tint = picks[0]
    out = {}
    for slot, hue in HUES.items():
        base = colorsys.hls_to_rgb(hue / 360, light, sat)
        # A preset colour close enough to this hue takes the slot outright.
        for c in picks:
            h, _l, s = colorsys.rgb_to_hls(*c)
            if s > .3 and _hue_gap(h * 360, hue) < 28:
                base = c
                break
        else:
            base = _mix(base, tint, .12)
        normal = _readable(base, bg, 4.5)
        h, l, s = colorsys.rgb_to_hls(*normal)
        bright = _readable(colorsys.hls_to_rgb(h, min(.88, l + .08), min(1, s * 1.1)), bg, 6)
        out[slot], out[slot + 8] = normal, bright
    out[0] = _mix(bg, fg, .14)
    out[8] = _readable(rgb(t['muted']), bg, 3.2)
    out[7] = _mix(fg, bg, .12)
    out[15] = _mix(fg, (1, 1, 1), .35)
    return {i: _hex(out[i]) for i in range(16)}


def config(t, name):
    validate(t)
    bg, accent = rgb(t['background']), rgb(t['accent'])
    sel = rgb(t['active_fill'])
    if _contrast(sel, bg) < 1.4:
        sel = _mix(bg, accent, .3)
    cursor_text = max(((0.04, 0.04, 0.05), (1, 1, 1)), key=lambda ink: _contrast(ink, accent))
    lines = ['# %s' % name,
             'background = %s' % t['background'],
             'foreground = %s' % t['text'],
             'cursor-color = %s' % t['accent'],
             'cursor-text = %s' % _hex(cursor_text),
             'selection-background = %s' % _hex(sel),
             'selection-foreground = %s' % t['text']]
    lines += ['palette = %d=%s' % kv for kv in palette(t).items()]
    return '\n'.join(lines) + '\n'


def _atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.read_text() == text:
            return False
    except OSError:
        pass
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.' + path.name)
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(text)
        os.replace(name, path)
    finally:
        if os.path.exists(name): os.unlink(name)
    return True


def publish(t):
    text = config(t, 'Night City · %s  (generated from ~/.config/nightcity/theme.json — edits are overwritten)' % t['name'])
    # Terminal text sits on this background, so keep it nearly solid whatever the widgets use.
    text += 'background-opacity = %.2f\n' % max(.9, min(1, t['opacity'] + .04))
    # The vibe's look first (it tells text from background by colour), then the
    # cursor effects on top, so the cursor's own glow is never mistaken for text.
    text += '\n# Shaders: the vibe\'s look, then the cursor trail on top.\n'
    text += 'custom-shader = %s\n' % (SHADERS / VIBE_SHADER.get(vibe_of(t), VIBE_SHADER['nightcity']))
    text += 'custom-shader = %s\n' % (SHADERS / CURSOR_SHADER)
    text += 'custom-shader-animation = true\n'
    if _atomic(OUT, text):
        # Ghostty reloads its configuration on SIGUSR2.
        subprocess.run(['pkill', '-USR2', '-x', 'ghostty'], capture_output=True)


def publish_presets():
    for p in sorted((ROOT / 'themes').glob('*.json')):
        t = json.loads(p.read_text())
        _atomic(GHOSTTY / 'themes' / ('nightcity-' + t['id']), config(t, 'Night City · ' + t['name']))


if __name__ == '__main__':
    publish_presets()
    publish(json.loads((ROOT / 'theme.json').read_text()))

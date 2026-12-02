#!/usr/bin/env python3
# Reads cava raw ascii frames from stdin and keeps only the latest one in a file for conky
# and the music deck. Bars are scaled by the output volume: PipeWire's monitor feed is
# taken before the master volume, so without this the bars ignore volume and mute.
import os, sys, time, subprocess, re

out = '/tmp/conky-cava.txt'; tmp = out + '.tmp'
VOL_EVERY = 1.0          # seconds between master-volume checks
vol, last_check = 1.0, 0.0


def master_volume():
    try:
        mute = subprocess.run(['pactl', 'get-sink-mute', '@DEFAULT_SINK@'],
                              capture_output=True, text=True, timeout=1).stdout
        if 'yes' in mute:
            return 0.0
        v = subprocess.run(['pactl', 'get-sink-volume', '@DEFAULT_SINK@'],
                           capture_output=True, text=True, timeout=1).stdout
        pcts = [int(x) for x in re.findall(r'(\d+)%', v)]
        return min(1.5, max(pcts) / 100) if pcts else 1.0
    except Exception:
        return vol


for line in sys.stdin:
    now = time.monotonic()
    if now - last_check >= VOL_EVERY:
        vol, last_check = master_volume(), now
    if vol != 1.0:
        vals = [v for v in line.strip().split(';') if v]
        try:
            line = ';'.join(str(min(100, round(int(v) * vol))) for v in vals) + ';\n'
        except ValueError:
            pass
    with open(tmp, 'w') as f:
        f.write(line)
    os.replace(tmp, out)

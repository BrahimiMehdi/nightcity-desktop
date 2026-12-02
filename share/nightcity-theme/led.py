#!/usr/bin/python3
"""Case, motherboard and memory LEDs that follow the Night City presets.

Talks to an MSI Mystic Light USB controller (the 185-byte feature-report kind found on
recent MSI boards) over hidraw. The controller keeps every zone in one 185-byte feature report;
this reads it, repaints only the colour and effect of zones that are already
lit, and sends it back, so brightness and LED counts stay as the firmware has
them. Nothing is saved to the controller's flash. The RGB memory is a separate
controller, handled by ram_led.py.

nightcity-led.service runs this with --daemon. It repaints whenever theme.json
or led.json changes (the widgets are sandboxed to ~/.config/nightcity and
cannot open /dev/hidraw themselves, so the theme panel only edits led.json),
and in the default "flow" mode it keeps the fans drifting between the preset's
accent and a neighbour of it. The drift is done from here, as plain colour
changes, so that it never dims the way the controller's own effects do.
"""
import argparse
import colorsys
import fcntl
import json
import math
import os
from pathlib import Path
import sys
import time

from nightcity_theme import ROOT, validate

HID_ID = '0003:00000DB0:00000076'   # MSI's shared Mystic Light USB id
BOARD = '7E14'                      # the serial starts with the board number
REPORT, SIZE, SAVE = 0x52, 185, 184
STATIC, CUSTOM_COLOR, SYNC_JRGB = 1, 0x80, 0x80
ONBOARD = 74
# name: (Mystic Light effect for the headers, ENE effect for the memory).
# Flow is a static colour on both that this daemon keeps moving.
EFFECTS = {'flow': (STATIC, 1), 'static': (STATIC, 1), 'wave': (23, 7), 'pulse': (21, 2), 'breathing': (2, 2),
           'meteor': (7, 7), 'visor': (27, 9), 'stack': (36, 7)}
RAM_EVERY = 3                        # the memory bus is slow; it gets every third frame
DEFAULT_EFFECT = 'flow'
SETTINGS = ROOT / 'led.json'
FLOW_PERIOD, FLOW_STEP = 14.0, .12   # seconds per cycle, seconds per frame
NEIGHBOUR = 28 / 360                 # how far round the hue wheel the accent's partner may sit
# name, offset (layout from OpenRGB's FeaturePacket_185)
ZONES = [('JRGB1', 1), ('JPIPE1', 11), ('JPIPE2', 21), ('JRAINBOW1', 31), ('JRAINBOW2', 42), ('JRAINBOW3', 53),
         ('ONBOARD', 74)] + [('ONBOARD%d' % i, 74 + i * 10) for i in range(1, 10)] + [('JRGB2', 174)]


def _ioctl(nr):
    # HIDIOCSFEATURE(len) is nr 6, HIDIOCGFEATURE(len) is nr 7
    return (3 << 30) | (SIZE << 16) | (ord('H') << 8) | nr


def find():
    for dev in sorted(Path('/sys/class/hidraw').glob('hidraw*')):
        try:
            info = dict(line.split('=', 1) for line in (dev / 'device/uevent').read_text().splitlines())
        except (OSError, ValueError):
            continue
        if info.get('HID_ID') == HID_ID:
            if not info.get('HID_UNIQ', '').startswith(BOARD):
                raise RuntimeError('LED controller is not an MS-' + BOARD + ' board; leaving it alone')
            return Path('/dev') / dev.name
    raise RuntimeError('No MSI Mystic Light controller found')


def connect():
    path = find()
    try:
        return os.open(path, os.O_RDWR)
    except PermissionError:
        raise RuntimeError('No access to %s; install 70-nightcity-led.rules (see led.py --help)' % path)


def read(fd):
    buf = bytearray(SIZE)
    buf[0] = REPORT
    got = fcntl.ioctl(fd, _ioctl(7), buf)
    if got != SIZE or buf[0] != REPORT:
        raise RuntimeError('Unexpected LED controller reply (%d bytes); leaving it alone' % got)
    return buf


def toward(a, b, amount):
    """Colour a moved part of the way to b around the hue wheel, so it stays vivid on LEDs."""
    (h1, s1, v1), (h2, s2, v2) = (colorsys.rgb_to_hsv(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))) for c in (a, b))
    if min(s1, s2) < .08:
        h1 = h2 = h1 if s1 >= s2 else h2    # a grey has no hue to travel from
    turn = ((h2 - h1 + .5) % 1) - .5        # the short way round
    rgb = colorsys.hsv_to_rgb((h1 + turn * amount) % 1, s1 + (s2 - s1) * amount, v1 + (v2 - v1) * amount)
    return '#%02x%02x%02x' % tuple(round(v * 255) for v in rgb)


def second(t):
    """The colour the LEDs lean toward: the secondary, unless the preset sets led_secondary (Gear 5: all white)."""
    return t.get('led_secondary') or t['secondary']


def partner(t):
    """The accent's neighbour on the way to the secondary colour: near enough to read as the same family."""
    hues = [colorsys.rgb_to_hsv(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0] for c in (t['accent'], second(t))]
    apart = abs(((hues[1] - hues[0] + .5) % 1) - .5)
    return toward(t['accent'], second(t), min(.3, NEIGHBOUR / apart) if apart else .3)


def settings():
    """The effect name and whether the lights are on, from led.json."""
    try:
        saved = json.loads(SETTINGS.read_text())
        name, on = saved.get('effect'), saved.get('on', True) is not False
    except (OSError, ValueError, AttributeError):
        name, on = None, True
    return (name if name in EFFECTS else DEFAULT_EFFECT), on


def save(**changes):
    name, on = settings()
    SETTINGS.write_text(json.dumps({'effect': name, 'on': on, **changes}) + '\n')


def repaint(packet, t, name=DEFAULT_EFFECT, on=True):
    """A copy of the packet with every lit zone running the effect in the preset's colours."""
    new = bytearray(packet)
    mode = EFFECTS[name][0] if on else STATIC
    # Off is black rather than the firmware's disabled state, which this would then never wake.
    accent, second = (bytes.fromhex(c[1:]) for c in (
        (t['accent'], partner(t)) if on else ('#000000', '#000000')))
    for _name, at in ZONES:
        if not new[at]:
            continue  # a zone the firmware has switched off stays off
        # The headers and the onboard master run the effect; the per-LED onboard slots stay plain, as shipped.
        new[at] = mode if at <= ONBOARD else STATIC
        new[at + 1:at + 4] = accent
        new[at + 5:at + 8] = second
        new[at + 4] &= ~0x03 & 0xff         # slowest speed
        new[at + 8] |= CUSTOM_COLOR
    # As shipped, and as OpenRGB does: the onboard zone drives JRGB for moving effects only.
    if mode == STATIC:
        new[ONBOARD + 4] &= ~SYNC_JRGB & 0xff
    else:
        new[ONBOARD + 4] |= SYNC_JRGB
    new[SAVE] = 0
    return new


def tinted(packet, color):
    """A copy of a static packet with every lit zone in this colour."""
    new = bytearray(packet)
    for _name, at in ZONES:
        if new[at]:
            new[at + 1:at + 4] = bytes.fromhex(color[1:])
    return new


def flow_color(t, now):
    """Where the drift is at this moment: mostly the accent, leaning out to its partner and back."""
    swing = (1 - math.cos(2 * math.pi * (now % FLOW_PERIOD) / FLOW_PERIOD)) / 2
    return toward(t['accent'], partner(t), swing ** 1.5)


def describe(packet):
    lines = []
    for name, at in ZONES:
        z = packet[at:at + 10]
        lines.append('%-10s effect %-3d #%s  brightness %-2d %s' % (name, z[0], z[1:4].hex(), (z[4] >> 2) & 0x1f, z.hex(' ')))
    return '\n'.join(lines)


def apply(t, dry_run=False):
    validate(t)
    fd = connect()
    try:
        old = read(fd)
        new = repaint(old, t, *settings())
        if dry_run:
            return old, new
        # Mystic Light sends the current state and then the new one; do the same.
        old[SAVE] = 0
        fcntl.ioctl(fd, _ioctl(6), old)
        time.sleep(.05)
        fcntl.ioctl(fd, _ioctl(6), new)
    finally:
        os.close(fd)
    return old, new


def ram_gradient(t, main):
    """Main colour for most of each stick, easing over to the secondary colour at one end."""
    return lambda along: toward(main, second(t), along ** 3)


def apply_ram(t, dry_run=False):
    import ram_led
    name, on = settings()
    return ram_led.apply(ram_gradient(t, t['accent']), EFFECTS[name][1] if on else ram_led.OFF, dry_run=dry_run)


def paint(t, show=False, dry_run=False):
    """Board and memory are separate controllers; one failing must not stop the other. Returns the errors."""
    errors = []
    new = None
    try:
        old, new = apply(t, dry_run=show)
        if show:
            print(describe(old))
        if dry_run:
            print('\n' + t['name'] + ' would send:\n' + describe(new))
    except (OSError, RuntimeError) as e:
        errors.append(str(e))
    try:
        lines = apply_ram(t, dry_run=show)
        if show:
            print('\n'.join(lines))
    except (OSError, RuntimeError) as e:
        errors.append(str(e))
    return new, errors


def stamps():
    out = []
    for path in (ROOT / 'theme.json', SETTINGS):
        try:
            out.append(path.stat().st_mtime_ns)
        except OSError:
            out.append(None)
    return out


def daemon():
    seen = said = None
    flowing = None          # (open controller, static packet, preset) while flow is running
    sticks = None           # the memory, held in direct mode alongside
    retry = frame = 0
    while True:
        now = time.time()
        current = stamps()
        if current != seen and now >= retry:
            if flowing:
                os.close(flowing[0])
                flowing = None
            if sticks:
                sticks.close()
                sticks = None
            try:
                t = validate(json.loads((ROOT / 'theme.json').read_text()))
                packet, errors = paint(t)
            except (OSError, ValueError, KeyError, TypeError) as e:   # theme.json caught mid-write
                packet, errors = None, [str(e)]
            if errors:
                retry = now + 5
                if errors != said:
                    print('; '.join(errors), file=sys.stderr, flush=True)
            if packet is not None:
                seen, retry = current, 0
                if settings() == ('flow', True):
                    try:
                        flowing = (connect(), packet, t)
                        import ram_led
                        sticks = ram_led.Live()
                    except (OSError, RuntimeError) as e:
                        errors.append(str(e))
            said = errors
        if flowing:
            fd, packet, t = flowing
            color = flow_color(t, now)
            frame += 1
            try:
                fcntl.ioctl(fd, _ioctl(6), tinted(packet, color))
            except OSError:
                os.close(fd)
                flowing, seen, retry = None, None, now + 5   # controller went away; start over shortly
            if sticks and frame % RAM_EVERY == 0:
                try:
                    sticks.frame(ram_gradient(t, color))
                except OSError as e:                          # the fans carry on without the memory
                    print('RAM LEDs: ' + str(e), file=sys.stderr, flush=True)
                    sticks.close()
                    sticks = None
        time.sleep(FLOW_STEP if flowing else .5)


def test():
    """Drive the board's headers with unmistakable output, to check that fans on them respond."""
    fd = connect()
    try:
        current = read(fd)
        current[SAVE] = 0
        # The effects the firmware boots with: rainbow on every header, synced from the onboard zone.
        rainbow = bytearray(current)
        for name, at in ZONES:
            rainbow[at] = 25 if name in ('JRGB1', 'ONBOARD6') else 26 if at <= ONBOARD else STATIC
            rainbow[at + 1:at + 4], rainbow[at + 5:at + 8] = b'\xff\x00\x00', b'\x00\xff\x00'
        rainbow[ONBOARD + 4], rainbow[ONBOARD + 8], rainbow[ONBOARD + 9] = 0xa8, 0x87, 0x04
        red = bytearray(current)
        for _name, at in ZONES:
            red[at:at + 4] = bytes([STATIC, 0xff, 0, 0])
        for label, packet in (('factory rainbow', rainbow), ('solid red', red), ('back to the theme', current)):
            print(label, flush=True)
            fcntl.ioctl(fd, _ioctl(6), packet)
            if packet is not current: time.sleep(8)
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='One-time setup, so the controller can be opened without root:\n'
               '  sudo install -m644 ~/.local/share/nightcity-theme/70-nightcity-led.rules /etc/udev/rules.d/\n'
               '  sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=hidraw')
    parser.add_argument('--daemon', action='store_true', help='Stay running: follow theme and setting changes, and animate flow')
    parser.add_argument('--effect', choices=sorted(EFFECTS), help='Switch to this effect and keep it (default: %s)' % DEFAULT_EFFECT)
    parser.add_argument('--on', action='store_true', help='Turn the lights on')
    parser.add_argument('--off', action='store_true', help='Turn the lights off until --on')
    parser.add_argument('--dump', action='store_true', help='Print the zones as the controller reports them; writes nothing')
    parser.add_argument('--dry-run', action='store_true', help='Print the zones before and after; writes nothing')
    parser.add_argument('--test', action='store_true', help='Show rainbow, then red, for 8 seconds each on the board headers')
    args = parser.parse_args()
    try:
        if args.test:
            return test()
        if args.effect:
            save(effect=args.effect)
        if args.on or args.off:
            save(on=not args.off)
        if args.daemon:
            return daemon()
        t = validate(json.loads((ROOT / 'theme.json').read_text()))
    except KeyboardInterrupt:
        return
    except (OSError, ValueError, KeyError, RuntimeError) as e:
        print(str(e), file=sys.stderr); sys.exit(1)
    _packet, errors = paint(t, show=args.dump or args.dry_run, dry_run=args.dry_run)
    if errors:
        print('\n'.join(errors), file=sys.stderr); sys.exit(1)

if __name__ == '__main__': main()

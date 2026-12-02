"""RGB memory that follows the Night City presets.

The Predator Vesta II sticks each carry an ENE lighting controller on the
chipset SMBus (register protocol from OpenRGB's ENESMBusController). Only
addresses that answer with the ENE signature and the known firmware name are
written to; the SPD and power chips that share the bus are never touched.
Nothing is saved to the sticks: led.py paints the active preset again at login.
"""
import ctypes
import fcntl
import os
from pathlib import Path

I2C_SLAVE, I2C_SMBUS = 0x0703, 0x0720
WRITE, READ = 0, 1
BYTE, BYTE_DATA, WORD_DATA, BLOCK_DATA = 1, 2, 3, 5
ADDRESSES = range(0x70, 0x78)
FIRMWARE = b'AUDA0-E6K5-0101'
REG_NAME, REG_CONFIG, REG_DIRECT, REG_MODE, REG_SPEED, REG_APPLY, REG_COLORS = 0x1000, 0x1C00, 0x8020, 0x8021, 0x8022, 0x80A0, 0x8160
REG_LIVE = 0x8100                    # colours shown as written while REG_DIRECT is set; no apply needed
OFF, STATIC, BREATHING, CHASE_FADE, CHASE = 0, 1, 2, 7, 9
SLOWEST, APPLY, MAX_LEDS = 4, 1, 10


class _Data(ctypes.Union):
    _fields_ = [('byte', ctypes.c_uint8), ('word', ctypes.c_uint16), ('block', ctypes.c_uint8 * 34)]


class _Ioctl(ctypes.Structure):
    _fields_ = [('read_write', ctypes.c_uint8), ('command', ctypes.c_uint8),
                ('size', ctypes.c_uint32), ('data', ctypes.POINTER(_Data))]


class Stick:
    def __init__(self, fd, address):
        self.fd, self.address = fd, address

    def _smbus(self, read_write, command, size, data=None):
        data = data or _Data()
        fcntl.ioctl(self.fd, I2C_SLAVE, self.address)
        fcntl.ioctl(self.fd, I2C_SMBUS, _Ioctl(read_write, command, size, ctypes.pointer(data)))
        return data.byte

    def _select(self, reg):
        data = _Data()
        data.word = ((reg << 8) & 0xff00) | (reg >> 8)
        self._smbus(WRITE, 0x00, WORD_DATA, data)

    def get(self, reg):
        # Pointing at a register and using it are two transfers; the lock keeps another
        # led.py (a --dump beside the daemon) from moving the pointer in between.
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        try:
            self._select(reg)
            return self._smbus(READ, 0x81, BYTE_DATA)
        finally:
            fcntl.flock(self.fd, fcntl.LOCK_UN)

    def set(self, reg, values):
        """Write up to three bytes starting at reg."""
        data = _Data()
        data.block[0] = len(values)
        data.block[1:1 + len(values)] = values
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        try:
            self._select(reg)
            self._smbus(WRITE, 0x03, BLOCK_DATA, data)
        finally:
            fcntl.flock(self.fd, fcntl.LOCK_UN)

    def is_ene(self):
        try:
            self._smbus(READ, 0, BYTE)
            if any(self._smbus(READ, 0xA0 + i, BYTE_DATA) != i for i in range(16)):
                return False
            return bytes(self.get(REG_NAME + i) for i in range(15)) == FIRMWARE
        except OSError:
            return False

    def state(self):
        count = min(self.get(REG_CONFIG + 2), MAX_LEDS)
        raw = bytes(self.get(REG_COLORS + i) for i in range(count * 3))
        # The controller stores each LED as red, blue, green.
        return self.get(REG_MODE), ['#%02x%02x%02x' % (raw[i], raw[i + 2], raw[i + 1]) for i in range(0, len(raw), 3)]

    def paint(self, color_at, mode):
        count = min(self.get(REG_CONFIG + 2), MAX_LEDS)
        if self.get(REG_DIRECT):
            self.set(REG_DIRECT, [0])
        for led in range(count):
            r, g, b = bytes.fromhex(color_at(led / max(1, count - 1))[1:])
            self.set(REG_COLORS + led * 3, [r, b, g])
        self.set(REG_MODE, [mode])
        self.set(REG_SPEED, [SLOWEST])
        self.set(REG_APPLY, [APPLY])


    def live(self, color_at, shown):
        """Show these colours at once, writing only the LEDs that differ from shown; returns what is shown now."""
        count = min(self.get(REG_CONFIG + 2), MAX_LEDS) if shown is None else len(shown)
        if shown is None:
            self.set(REG_DIRECT, [1])
            self.set(REG_APPLY, [APPLY])
            shown = [None] * count
        colors = [color_at(led / max(1, count - 1)) for led in range(count)]
        for led, (color, old) in enumerate(zip(colors, shown)):
            if color != old:
                r, g, b = bytes.fromhex(color[1:])
                self.set(REG_LIVE + led * 3, [r, b, g])
        return colors


class Live:
    """Every stick held in direct mode, for colours that keep moving."""

    def __init__(self):
        self.fd = os.open(_bus(), os.O_RDWR)
        self.sticks = [[s, None] for s in (Stick(self.fd, a) for a in ADDRESSES) if s.is_ene()]

    def frame(self, color_at):
        for pair in self.sticks:
            pair[1] = pair[0].live(color_at, pair[1])

    def close(self):
        os.close(self.fd)


def _bus():
    for bus in sorted(Path('/sys/bus/i2c/devices').glob('i2c-*')):
        try:
            if (bus / 'name').read_text().startswith('SMBus I801'):
                return Path('/dev') / bus.name
        except OSError:
            pass
    raise RuntimeError('No chipset SMBus found for the RAM LEDs')


def apply(color_at, mode, dry_run=False):
    """Run this effect on every stick, each LED coloured by color_at(0..1 along the stick).

    Returns one description per stick.
    """
    path = _bus()
    try:
        fd = os.open(path, os.O_RDWR)
    except PermissionError:
        raise RuntimeError('No access to %s for the RAM LEDs' % path)
    try:
        sticks = [s for s in (Stick(fd, a) for a in ADDRESSES) if s.is_ene()]
        if not sticks:
            raise RuntimeError('No RGB memory found')
        lines = []
        for s in sticks:
            if not dry_run:
                s.paint(color_at, mode)
            now, colors = s.state()
            lines.append('RAM 0x%02x  effect %-3d %s' % (s.address, now, ' '.join(colors)))
        return lines
    finally:
        os.close(fd)

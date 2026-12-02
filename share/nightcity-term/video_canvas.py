"""Looping, silent video for the terminal widget's canvas.

A vibe may name a folder of clips (VIBES[...]['videos'] in nightcity_theme.py). Each clip
is decoded by GStreamer, scaled once to cover the canvas, and handed to the host as a
cairo surface; the audio track is never decoded. Clips loop until another is selected.

Clips play as they are, but a full-HD file costs CPU for pixels the panel never shows.
To add one cut down to the canvas (silent, 24 fps, usually a few MB):

    python3 video_canvas.py add ~/Downloads/clip.mp4 [name] [--start 0:12 --length 0:20]

which writes ~/Videos/Clair Obscur/<name>.mp4 with ffmpeg and leaves the original alone.
"""
import os
import subprocess
import sys

import cairo
import numpy as np
import gi
gi.require_version('Gst', '1.0')
gi.require_version('GstPbutils', '1.0')
from gi.repository import Gst, GstPbutils  # noqa: E402

VIDEO_EXT = ('.mp4', '.webm', '.mkv', '.mov', '.m4v', '.avi')
GST_PLAY_FLAG_VIDEO = 0x1


def available(folder):
    """Clips of a folder, in filename order (a leading '_' or '.' hides a file)."""
    folder = os.path.expanduser(folder or '')
    try:
        return [os.path.join(folder, f) for f in sorted(os.listdir(folder))
                if f.lower().endswith(VIDEO_EXT) and f[0] not in '._' and os.path.isfile(os.path.join(folder, f))]
    except OSError:
        return []


def title(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    stem = stem.split('_', 1)[1] if stem[:2].isdigit() and '_' in stem else stem     # 01_name -> name
    return ' '.join(stem.replace('_', ' ').replace('-', ' ').split()).upper()[:36]


# dark to bright; every glyph is in JetBrainsMono
RAMP = np.array(list(" .·:;-~=+*xoX#%@"))


class Ascii:
    """Types a clip out on the terminal grid: one character per cell, its weight from the
    cell's brightness, its colour from the widget palette (see palette() in the host)."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.lo, self.hi = 0.02, 0.9
        self.edges = None

    def frame(self, data, sw, sh, w, h):
        """data: BGRx bytes of an sw x sh frame; w x h: the canvas, centred in it."""
        img = np.frombuffer(data, dtype=np.uint8).reshape(sh, sw, 4)
        y0, x0 = (sh - h) // 2, (sw - w) // 2
        img = img[y0:y0 + h, x0:x0 + w, :3]
        if self.edges is None:
            self.edges = ((np.arange(self.rows) * h / self.rows).astype(int),
                          (np.arange(self.cols) * w / self.cols).astype(int))
            ys, xs = self.edges
            self.count = (np.diff(np.append(ys, h))[:, None] * np.diff(np.append(xs, w))[None, :]).astype('f4')
        ys, xs = self.edges
        cell = np.add.reduceat(np.add.reduceat(img.astype(np.uint32), ys, axis=0), xs, axis=1)
        cell = cell / (self.count[:, :, None] * 255.0)
        b, g, r = cell[:, :, 0], cell[:, :, 1], cell[:, :, 2]
        luma = 0.114 * b + 0.587 * g + 0.299 * r
        # stretch each scene to the whole ramp, easing so cuts do not make the picture pump
        lo, hi = np.percentile(luma, (2, 99.5))
        self.lo += (lo - self.lo) * 0.15
        self.hi += (max(hi, lo + 0.15) - self.hi) * 0.15
        v = np.clip((luma - self.lo) / (self.hi - self.lo), 0, 1) ** 0.62      # open the shadows up
        chars = RAMP[(v * (len(RAMP) - 1) + 0.5).astype(int)]
        # colour: shadows in steel, the body of the picture in the accent, lights in white;
        # anything distinctly red takes the secondary, and the hottest lights the warning tone
        level = np.clip((v * 3).astype(int), 0, 2)
        colors = np.where(v < 0.34, 1 + np.clip((v * 9).astype(int), 0, 2), 7 + level)
        colors = np.where(v > 0.80, 11, colors)
        colors = np.where((v > 0.62) & (v <= 0.80), 10, colors)
        warm = (r - b) / (luma + 0.05)
        colors = np.where((v > 0.80) & (warm > 0.45), 13, colors)
        red = (r > g * 1.45) & (r > b * 1.45) & (v > 0.10)
        colors = np.where(red, 4 + level, colors)
        colors = np.where(v < 0.035, 0, colors).astype(np.int16)
        return chars, colors


class VideoError(Exception):
    pass


class VideoCanvas:
    def __init__(self, path, width, height):
        Gst.init(None)
        self.w, self.h = int(width), int(height)
        self.error = None
        self.surface = None
        self.data = None
        uri = Gst.filename_to_uri(os.path.realpath(path))
        try:
            info = GstPbutils.Discoverer.new(5 * Gst.SECOND).discover_uri(uri)
            stream = info.get_video_streams()[0]
        except Exception as e:
            raise VideoError('%s: %s' % (os.path.basename(path), ' '.join(str(e).split()) or 'no video stream'))
        vw, vh = stream.get_width(), stream.get_height()
        par = (stream.get_par_num() or 1) / (stream.get_par_denom() or 1)
        fps = stream.get_framerate_num() / (stream.get_framerate_denom() or 1) if stream.get_framerate_num() else 30
        self.fps = int(min(30, max(10, round(fps))))
        # cover the canvas: scale so nothing is letterboxed, the overflow is cropped by the host
        scale = max(self.w / (vw * par), self.h / vh)
        self.sw = max(self.w, int(round(vw * par * scale / 2)) * 2)
        self.sh = max(self.h, int(round(vh * scale / 2)) * 2)
        sink = Gst.parse_bin_from_description(
            'videoconvert ! videoscale ! video/x-raw,format=BGRx,width=%d,height=%d,pixel-aspect-ratio=1/1 '
            '! appsink name=out max-buffers=1 drop=true sync=true' % (self.sw, self.sh), True)
        self.appsink = sink.get_by_name('out')
        self.player = Gst.ElementFactory.make('playbin', None)
        self.player.set_property('flags', GST_PLAY_FLAG_VIDEO)       # picture only: no audio, no subtitles
        self.player.set_property('video-sink', sink)
        self.player.set_property('uri', uri)
        self.bus = self.player.get_bus()
        self.playing = False
        self.play(True)

    def play(self, on):
        """Pause while something else covers the canvas, so nothing is decoded unseen."""
        if on != self.playing and not self.error:
            self.playing = on
            self.player.set_state(Gst.State.PLAYING if on else Gst.State.PAUSED)

    def frame(self, wait=0.0):
        """The newest decoded frame as a cairo surface (None until the first one arrives)."""
        while True:
            m = self.bus.pop_filtered(Gst.MessageType.EOS | Gst.MessageType.ERROR)
            if m is None:
                break
            if m.type == Gst.MessageType.EOS:                        # loop
                self.player.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, 0)
            else:
                self.error = ' '.join(m.parse_error()[0].message.split())
                self.player.set_state(Gst.State.NULL)
                return self.surface
        sample = self.appsink.emit('try-pull-sample', int(wait * Gst.SECOND))
        if sample:
            buf = sample.get_buffer()
            ok, info = buf.map(Gst.MapFlags.READ)
            if ok:
                try:
                    if len(info.data) >= self.sw * self.sh * 4:
                        self.data = bytearray(info.data[:self.sw * self.sh * 4])
                        self.surface = cairo.ImageSurface.create_for_data(
                            self.data, cairo.FORMAT_RGB24, self.sw, self.sh, self.sw * 4)
                finally:
                    buf.unmap(info)
        return self.surface

    def seek(self, seconds):
        """Jump into the clip (used by --render to preview a moment other than the first frame)."""
        self.player.get_state(5 * Gst.SECOND)
        self.player.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE, int(seconds * Gst.SECOND))
        self.player.get_state(5 * Gst.SECOND)

    def close(self):
        self.player.set_state(Gst.State.NULL)
        self.surface = None


def add(source, name=None, start=None, length=None, folder='~/Videos/Clair Obscur', size=(924, 486)):
    """Write a canvas-sized, silent copy of `source` into the clip folder; returns its path."""
    folder = os.path.expanduser(folder)
    os.makedirs(folder, exist_ok=True)
    name = name or os.path.splitext(os.path.basename(source))[0]
    target = os.path.join(folder, name + '.mp4')
    if os.path.realpath(target) == os.path.realpath(source):
        raise VideoError('That clip is already in the folder; give the copy another name.')
    cmd = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y']
    if start:
        cmd += ['-ss', start]
    cmd += ['-i', source]
    if length:
        cmd += ['-t', length]
    cmd += ['-an', '-sn', '-vf', 'scale=%d:%d:force_original_aspect_ratio=increase:force_divisible_by=2,fps=24' % size,
            '-c:v', 'libx264', '-preset', 'slow', '-crf', '20', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', target]
    subprocess.run(cmd, check=True)
    return target


if __name__ == '__main__':
    args = sys.argv[1:]
    opts = {}
    for flag in ('--start', '--length'):
        if flag in args:
            i = args.index(flag)
            opts[flag[2:]] = args[i + 1]
            del args[i:i + 2]
    if len(args) < 2 or args[0] != 'add':
        sys.exit(__doc__)
    try:
        print(add(args[1], args[2] if len(args) > 2 else None, **opts))
    except (VideoError, subprocess.CalledProcessError, OSError) as e:
        sys.exit(str(e))

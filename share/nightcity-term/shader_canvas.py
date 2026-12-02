"""Offscreen GLSL canvas for the terminal widget.

Each shaders/<vibe>/NN_name.frag is a Shadertoy-style fragment shader:

    // name: THE MONOLITH        header title
    // file: acte I              small sub-label
    // fps: 30                   optional, 10-60 (default 30)
    void mainImage(out vec4 fragColor, in vec2 fragCoord) { ... }

It is compiled between shaders/common.glsl (uniforms + noise and paint helpers) and an
epilogue that fades the picture into the panel and lays the canvas weave over it. The
frame is drawn into a texture and read back into a cairo surface, so the host keeps
drawing the panel, header and theme picker exactly as before.

Uniforms:  iTime, iResolution (xy = pixels), iMouse (xy pixels, y up; z = 1 while the
pointer is over the canvas), uAccent / uSecondary / uInk / uText / uMuted / uWarn (the
live theme colours), iLevel / iBass / iTreble and iBands[12] (0..1, the cava spectrum
the HUD equaliser uses; all zero when nothing plays), uBase (panel opacity, 0 = BG off).

shaders/<vibe>/film.glsl is not a picture of its own: when it exists, the mode's video
clips are drawn through it (FX in the header turns that off). It reads the current frame
with video(fragCoord), which returns the clip's colour under that canvas pixel.
"""
import ctypes
import os
import re
import time

import cairo
import gi
gi.require_version('Gdk', '3.0')
gi.require_version('Gtk', '3.0')
from gi.repository import Gdk, Gtk  # noqa: E402

# NVIDIA's driver spins a core while a read-back waits for the GPU; sleeping costs nothing visible here.
os.environ.setdefault('__GL_YIELD', 'USLEEP')

HERE = os.path.dirname(os.path.abspath(__file__))
SHADER_DIR = os.path.join(HERE, 'shaders')
CAVA = '/tmp/conky-cava.txt'
BANDS = 12

VERTEX = '''#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
'''
EPILOGUE = '''
out vec4 nc_out;
void main() {
    // Row 0 of the read-back is the top of the picture: hand shaders a y-up coordinate.
    vec2 fc = vec2(gl_FragCoord.x, iResolution.y - gl_FragCoord.y);
    vec4 c = vec4(0.0, 0.0, 0.0, 1.0);
    mainImage(c, fc);
    vec3 col = max(c.rgb, 0.0);
    vec2 uv = fc / iResolution.xy;
    // canvas weave and a breath of grain, so flat areas still read as painted
    col *= 0.94 + 0.06 * weave(fc);
    col += (hash12(fc + fract(iTime) * 61.0) - 0.5) * 0.018;
    // melt into the panel instead of ending on a hard rectangle
    vec2 e = smoothstep(vec2(0.0), vec2(26.0), min(fc, iResolution.xy - fc));
    float edge = e.x * e.y;
    col = mix(uInk, col, edge);
    float luma = dot(col, vec3(0.299, 0.587, 0.114));
    float a = mix(uBase, 1.0, smoothstep(0.02, 0.45, luma) * edge);
    nc_out = vec4(clamp(col, 0.0, 1.0) * a, a).bgra;      // cairo ARGB32, premultiplied
}
'''

GL_FRAGMENT_SHADER, GL_VERTEX_SHADER = 0x8B30, 0x8B31
GL_COMPILE_STATUS, GL_LINK_STATUS = 0x8B81, 0x8B82
GL_TEXTURE_2D, GL_RGBA, GL_RGBA8, GL_UNSIGNED_BYTE = 0x0DE1, 0x1908, 0x8058, 0x1401
GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_COMPLETE = 0x8D40, 0x8CE0, 0x8CD5
GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_NEAREST = 0x2801, 0x2800, 0x2600
GL_TRIANGLES, GL_BLEND, GL_DEPTH_TEST, GL_PACK_ALIGNMENT = 0x0004, 0x0BE2, 0x0B71, 0x0D05
GL_BGRA, GL_LINEAR, GL_CLAMP_TO_EDGE, GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T = 0x80E1, 0x2601, 0x812F, 0x2802, 0x2803

_u, _i, _f, _p = ctypes.c_uint, ctypes.c_int, ctypes.c_float, ctypes.c_void_p
_SIGS = {
    'glCreateShader': (_u, [_u]), 'glCompileShader': (None, [_u]), 'glDeleteShader': (None, [_u]),
    'glShaderSource': (None, [_u, _i, ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(_i)]),
    'glGetShaderiv': (None, [_u, _u, ctypes.POINTER(_i)]),
    'glGetShaderInfoLog': (None, [_u, _i, ctypes.POINTER(_i), ctypes.c_char_p]),
    'glCreateProgram': (_u, []), 'glAttachShader': (None, [_u, _u]), 'glLinkProgram': (None, [_u]),
    'glGetProgramiv': (None, [_u, _u, ctypes.POINTER(_i)]),
    'glGetProgramInfoLog': (None, [_u, _i, ctypes.POINTER(_i), ctypes.c_char_p]),
    'glUseProgram': (None, [_u]), 'glDeleteProgram': (None, [_u]),
    'glGetUniformLocation': (_i, [_u, ctypes.c_char_p]),
    'glUniform1f': (None, [_i, _f]), 'glUniform3f': (None, [_i, _f, _f, _f]),
    'glUniform1i': (None, [_i, _i]), 'glUniform4f': (None, [_i, _f, _f, _f, _f]),
    'glUniform1fv': (None, [_i, _i, ctypes.POINTER(_f)]),
    'glGenVertexArrays': (None, [_i, ctypes.POINTER(_u)]), 'glBindVertexArray': (None, [_u]),
    'glGenFramebuffers': (None, [_i, ctypes.POINTER(_u)]), 'glBindFramebuffer': (None, [_u, _u]),
    'glGenTextures': (None, [_i, ctypes.POINTER(_u)]), 'glBindTexture': (None, [_u, _u]),
    'glTexImage2D': (None, [_u, _i, _i, _i, _i, _i, _u, _u, _p]),
    'glTexParameteri': (None, [_u, _u, _i]),
    'glFramebufferTexture2D': (None, [_u, _u, _u, _u, _i]),
    'glCheckFramebufferStatus': (_u, [_u]),
    'glViewport': (None, [_i, _i, _i, _i]), 'glDrawArrays': (None, [_u, _i, _i]),
    'glReadPixels': (None, [_i, _i, _i, _i, _u, _u, _p]),
    'glDisable': (None, [_u]), 'glPixelStorei': (None, [_u, _i]),
}
_gl = None


def gl():
    global _gl
    if _gl is None:
        lib = ctypes.CDLL('libGL.so.1')
        for name, (res, args) in _SIGS.items():
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = res, args
        _gl = lib
    return _gl


class ShaderError(Exception):
    pass


def available(vibe):
    """Shader files of a vibe, in filename order."""
    folder = os.path.join(SHADER_DIR, vibe)
    try:
        return [os.path.join(folder, f) for f in sorted(os.listdir(folder))
                if f.endswith('.frag') and not f.startswith('_')]
    except OSError:
        return []


def meta(path):
    """name / file / fps from the leading // key: value comments."""
    out = {'name': os.path.basename(path)[:-5].split('_', 1)[-1].upper(), 'file': '', 'fps': 30}
    try:
        with open(path, encoding='utf-8') as f:
            for line in f:
                m = re.match(r'\s*//\s*(name|file|fps)\s*:\s*(.+?)\s*$', line)
                if m:
                    out[m.group(1)] = m.group(2)
                elif line.strip() and not line.lstrip().startswith('//'):
                    break
    except OSError:
        pass
    try:
        out['fps'] = min(60, max(10, int(out['fps'])))
    except ValueError:
        out['fps'] = 30
    return out


class Audio:
    """Smoothed copy of the cava frame the HUD equaliser reads; silent when it is missing."""

    def __init__(self):
        self.bands = [0.0] * BANDS
        self.level = self.bass = self.treble = 0.0

    def update(self):
        raw = []
        try:
            if time.time() - os.stat(CAVA).st_mtime < 2:
                with open(CAVA) as f:
                    raw = [min(1.0, max(0.0, int(v) / 100)) for v in f.read().strip().strip(';').split(';') if v]
        except (OSError, ValueError):
            raw = []
        if raw:
            step = len(raw) / BANDS
            new = [max(raw[int(i * step):max(int(i * step) + 1, int((i + 1) * step))]) for i in range(BANDS)]
        else:
            new = [0.0] * BANDS
        # quick attack, slow release: the picture swells with the music instead of flickering
        self.bands = [n if n > o else o + (n - o) * .12 for n, o in zip(new, self.bands)]
        self.bass = sum(self.bands[:3]) / 3
        self.treble = sum(self.bands[-4:]) / 4
        self.level = sum(self.bands) / BANDS


class ShaderCanvas:
    """One GL context, one framebuffer, one program at a time."""

    def __init__(self, gdk_window, width, height):
        self.w, self.h = int(width), int(height)
        self.ctx = gdk_window.create_gl_context()
        self.ctx.set_required_version(3, 3)
        self.ctx.realize()
        self.ctx.make_current()
        g = gl()
        ids = (_u * 1)()
        g.glGenVertexArrays(1, ids); self.vao = ids[0]
        g.glGenTextures(1, ids); self.tex = ids[0]
        g.glBindTexture(GL_TEXTURE_2D, self.tex)
        g.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, self.w, self.h, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        g.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        g.glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        g.glGenFramebuffers(1, ids); self.fbo = ids[0]
        g.glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)
        g.glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, self.tex, 0)
        if g.glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
            raise ShaderError('framebuffer incomplete')
        self.buf = bytearray(self.w * self.h * 4)
        self.cbuf = (ctypes.c_ubyte * len(self.buf)).from_buffer(self.buf)
        self.surface = cairo.ImageSurface.create_for_data(self.buf, cairo.FORMAT_ARGB32, self.w, self.h, self.w * 4)
        # the video frame a film shader reads; (re)allocated when a clip of another size arrives
        g.glGenTextures(1, ids); self.video_tex = ids[0]
        g.glBindTexture(GL_TEXTURE_2D, self.video_tex)
        for key, value in ((GL_TEXTURE_MIN_FILTER, GL_LINEAR), (GL_TEXTURE_MAG_FILTER, GL_LINEAR),
                           (GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE), (GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)):
            g.glTexParameteri(GL_TEXTURE_2D, key, value)
        self.video_size = None
        self.video_data = None
        self.vs = self._compile(GL_VERTEX_SHADER, VERTEX)
        self.program = 0
        self.loc = {}
        self.audio = Audio()
        with open(os.path.join(SHADER_DIR, 'common.glsl'), encoding='utf-8') as f:
            self.common = f.read()
        Gdk.GLContext.clear_current()

    def _compile(self, kind, source):
        g = gl()
        sh = g.glCreateShader(kind)
        src = ctypes.c_char_p(source.encode('utf-8'))
        g.glShaderSource(sh, 1, ctypes.byref(src), None)
        g.glCompileShader(sh)
        ok = _i(0)
        g.glGetShaderiv(sh, GL_COMPILE_STATUS, ctypes.byref(ok))
        if not ok.value:
            log = ctypes.create_string_buffer(4096)
            g.glGetShaderInfoLog(sh, 4096, None, log)
            g.glDeleteShader(sh)
            raise ShaderError(log.value.decode('utf-8', 'replace').strip())
        return sh

    def load(self, path):
        """Compile one shader file; raises ShaderError with the driver's log."""
        with open(path, encoding='utf-8') as f:
            body = f.read()
        # '#line' keeps the driver's error line numbers pointing into the shader file itself
        source = '#version 330 core\n' + self.common + '\n#line 1\n' + body + EPILOGUE
        self.ctx.make_current()
        try:
            g = gl()
            fs = self._compile(GL_FRAGMENT_SHADER, source)
            prog = g.glCreateProgram()
            g.glAttachShader(prog, self.vs)
            g.glAttachShader(prog, fs)
            g.glLinkProgram(prog)
            g.glDeleteShader(fs)
            ok = _i(0)
            g.glGetProgramiv(prog, GL_LINK_STATUS, ctypes.byref(ok))
            if not ok.value:
                log = ctypes.create_string_buffer(4096)
                g.glGetProgramInfoLog(prog, 4096, None, log)
                g.glDeleteProgram(prog)
                raise ShaderError(log.value.decode('utf-8', 'replace').strip())
            if self.program:
                g.glDeleteProgram(self.program)
            self.program = prog
            self.loc = {n: g.glGetUniformLocation(prog, n.encode()) for n in (
                'iTime', 'iResolution', 'iMouse', 'uAccent', 'uSecondary', 'uInk', 'uText', 'uMuted',
                'uWarn', 'uBase', 'iLevel', 'iBass', 'iTreble', 'iBands', 'iChannel0', 'iVideo')}
        finally:
            Gdk.GLContext.clear_current()

    def render(self, t, colors, base, mouse=None, frame=None):
        """Draw one frame; returns the cairo surface (valid until the next call).
        `frame` is (BGRx bytes, width, height) of the video a film shader works on."""
        if not self.program:
            return None
        self.audio.update()
        self.ctx.make_current()
        g = gl()
        g.glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)
        g.glViewport(0, 0, self.w, self.h)
        g.glDisable(GL_BLEND)
        g.glDisable(GL_DEPTH_TEST)
        g.glUseProgram(self.program)
        g.glBindVertexArray(self.vao)
        loc = self.loc
        g.glUniform1f(loc['iTime'], t)
        g.glUniform3f(loc['iResolution'], self.w, self.h, 1.0)
        if mouse:
            g.glUniform3f(loc['iMouse'], mouse[0], self.h - mouse[1], 1.0)
        else:
            g.glUniform3f(loc['iMouse'], self.w * .5, self.h * .5, 0.0)
        for name, col in colors.items():
            g.glUniform3f(loc[name], *col)
        g.glUniform1f(loc['uBase'], base)
        a = self.audio
        g.glUniform1f(loc['iLevel'], a.level)
        g.glUniform1f(loc['iBass'], a.bass)
        g.glUniform1f(loc['iTreble'], a.treble)
        g.glUniform1fv(loc['iBands'], BANDS, (_f * BANDS)(*a.bands))
        if frame:
            data, fw, fh = frame
            g.glBindTexture(GL_TEXTURE_2D, self.video_tex)
            if data is not self.video_data:                    # a new frame was decoded since the last draw
                pixels = (ctypes.c_ubyte * len(data)).from_buffer(data)
                g.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, fw, fh, 0, GL_BGRA, GL_UNSIGNED_BYTE, pixels)
                self.video_data, self.video_size = data, (fw, fh)
            g.glUniform1i(loc['iChannel0'], 0)
            # frame size, and where the canvas sits inside it (the clip covers the canvas, centred)
            g.glUniform4f(loc['iVideo'], fw, fh, (fw - self.w) // 2, (fh - self.h) // 2)
        g.glDrawArrays(GL_TRIANGLES, 0, 3)
        g.glPixelStorei(GL_PACK_ALIGNMENT, 4)
        self.surface.flush()
        g.glReadPixels(0, 0, self.w, self.h, GL_RGBA, GL_UNSIGNED_BYTE, self.cbuf)
        self.surface.mark_dirty()
        Gdk.GLContext.clear_current()
        return self.surface


def hidden_window():
    """A realized, never shown window: enough to own a GL context for --render."""
    win = Gtk.Window()
    win.realize()
    return win

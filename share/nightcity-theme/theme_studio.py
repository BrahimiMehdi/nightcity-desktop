#!/usr/bin/env python3
"""Theme Studio: make your own Night City theme without touching JSON.

    nightcity theme studio            start from the active theme
    nightcity theme studio sakura     start from (or edit) a theme by id

Pick the eight colours, the corner shape, the panel opacity, the mode and a wallpaper for tall
and wide screens (a local file or a link). The preview on the right is drawn by the same kit the
widgets use, so what you see is what the desktop gets. Save writes
~/.config/nightcity/themes/<id>.json (the format is in docs/THEMES.md); Save & apply also
switches the desktop to it. Export / Import move a theme file anywhere you like.
"""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

import cairo
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from nightcity_theme import ROOT, VIBES, Theme, rgb, validate  # noqa: E402
from nightcity_kit import Kit  # noqa: E402

THEMES = ROOT / 'themes'
ROLES = (('accent', 'Accent', 'titles, active controls, the strongest highlight'),
         ('secondary', 'Secondary', 'outlines, bars, supporting highlights'),
         ('background', 'Background', 'the panel surface'),
         ('text', 'Text', 'readable content'),
         ('muted', 'Muted', 'labels, inactive parts'),
         ('warning', 'Warning', 'warm highlights, alerts'),
         ('active_fill', 'Active fill', 'pressed / selected surfaces'),
         ('hover_fill', 'Hover fill', 'surfaces under the pointer'))
BLANK = {'id': 'my-theme', 'name': 'My theme', 'description': 'A theme of my own.',
         'accent': '#ff2a4d', 'secondary': '#2de2e6', 'background': '#0d0f1a', 'text': '#e6e9f2',
         'muted': '#6b7089', 'warning': '#ffb84d', 'active_fill': '#1a0910', 'hover_fill': '#10121f',
         'corners': 'cut', 'radius': 16, 'opacity': .9, 'auto_wallpaper': True}


def slug(name):
    s = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    return s or 'my-theme'


def hexof(rgba):
    return '#%02x%02x%02x' % tuple(round(c * 255) for c in (rgba.red, rgba.green, rgba.blue))


def mix(a, b, f):
    return '#%02x%02x%02x' % tuple(round((x + (y - x) * f) * 255) for x, y in zip(rgb(a), rgb(b)))


def load_themes():
    out = {}
    for p in sorted(THEMES.glob('*.json')):
        try:
            t = validate(json.loads(p.read_text()))
            out[t['id']] = t
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def current():
    try:
        return json.loads((ROOT / 'theme.json').read_text())
    except (OSError, ValueError):
        return {}


class Preview(Gtk.DrawingArea):
    """A miniature of the desktop, painted with the theme being edited."""

    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.set_size_request(460, 560)
        self.thumb = {}                          # orientation -> (source, surface)
        self.connect('draw', self.draw)

    def wallpaper(self, w, h):
        t = self.studio.t
        wp = (t.get('wallpapers') or {})
        rec = wp.get('portrait') or wp.get('landscape')
        if not rec:
            return None
        src = rec.get('file') or rec.get('url')
        cached = self.thumb.get('p')
        if cached and cached[0] == src:
            return cached[1]
        path = Path(src).expanduser() if rec.get('file') else None
        if path is None:
            try:
                from wallpaper import SRC
                import hashlib
                for p in SRC.glob(hashlib.sha1(src.encode()).hexdigest()[:16] + '*'):
                    path = p
            except Exception:
                path = None
        surface = None
        if path and path.exists():
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
                scale = max(w / pb.get_width(), h / pb.get_height())
                pb = pb.scale_simple(max(1, int(pb.get_width() * scale)), max(1, int(pb.get_height() * scale)),
                                     GdkPixbuf.InterpType.BILINEAR)
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
                cr = cairo.Context(surface)
                Gdk.cairo_set_source_pixbuf(cr, pb, (w - pb.get_width()) / 2, (h - pb.get_height()) / 2)
                cr.paint()
                cr.set_source_rgba(0, 0, 0, 1 - float(rec.get('brightness', .7)))
                cr.paint()
            except GLib.Error:
                surface = None
        self.thumb['p'] = (src, surface)
        return surface

    def draw(self, _w, cr):
        t = self.studio.t
        W, H = self.get_allocated_width(), self.get_allocated_height()
        bg = self.wallpaper(W, H)
        if bg:
            cr.set_source_surface(bg, 0, 0)
        else:
            g = cairo.LinearGradient(0, 0, 0, H)
            g.add_color_stop_rgb(0, *[c * .5 for c in rgb(t['background'])])
            g.add_color_stop_rgb(1, *rgb(t['background']))
            cr.set_source(g)
        cr.paint()
        ns = {'RED': rgb(t['accent']), 'TEAL': rgb(t['secondary']), 'INK': rgb(t['background']),
              'TXT': rgb(t['text']), 'DIM': rgb(t['muted']), 'AMB': rgb(t['warning'])}
        theme = Theme.__new__(Theme)
        theme.ns, theme.t, theme.original, theme.stamp, theme.glide = ns, t, {}, None, None
        ns['_THEME'] = theme
        k = Kit(ns)
        pw = W - 40
        self.panel(cr, k, theme, 20, 20, pw, 230, t)
        cr.save()
        cr.translate(20, 20)
        k.head(cr, theme.label('AI LINK'), sub='SYNC 2M AGO')
        k.button(cr, pw - 24 - 96, 12, 96, 26, 'SYNC', icon='sync')
        k.rule(cr, 24, 52, pw - 48)
        rows = (('WEEK', .52, .40), ('5 HRS', .31, .55), ('MONTH', .88, .60))
        for i, (label, v, pace) in enumerate(rows):
            y = 80 + i * 32
            k.label(cr, label, 24, y + 4)
            k.meter(cr, 96, y - 3, pw - 96 - 120, v, pace=pace)
            k.text(cr, '%d%%' % round(v * 100), pw - 70, y + 5, 13, k.warn if v > pace else k.text_col,
                   bold=True, font='Orbitron', align='right')
            k.arc(cr, pw - 44, y + 1, 7, 1 - pace)
        k.button(cr, 24, 186, 110, 26, 'ON AIR', state='on', icon='power')
        k.button(cr, 142, 186, 80, 26, 'HOVER', state='hover')
        k.button(cr, 230, 186, 80, 26, 'IDLE')
        for j, st in enumerate(('SUCCESS', 'FAILURE', 'PENDING', 'LIVE')):
            k.pip(cr, pw - 100 + j * 20, 199, st)
        cr.restore()
        # a slice of the GitHub view: the contribution grid with its levels
        self.panel(cr, k, theme, 20, 266, pw, 150, t)
        cr.save()
        cr.translate(20, 266)
        k.head(cr, 'GITHUB', sub='@you')
        cols = int((pw - 48) // 13)
        for c in range(cols):
            for r in range(7):
                lv = int((math.sin(c * .7 + r * 1.3) * .5 + .5) * 4.99 * ((c + 4) / (cols + 4)))
                x, y = 24 + c * 13, 48 + r * 13
                if lv:
                    cr.set_source_rgb(*[a + (b - a) * (.35 + .65 * (0, .3, .52, .76, 1)[lv])
                                        for a, b in zip(rgb(t['background']), rgb(t['accent']))])
                else:
                    cr.set_source_rgba(*rgb(t['muted']), .13)
                cr.rectangle(x, y, 10, 10)
                cr.fill()
        cr.restore()
        # the radio list: quiet rows, the playing one in colour
        self.panel(cr, k, theme, 20, 432, pw, 120, t)
        cr.save()
        cr.translate(20, 432)
        k.head(cr, theme.label('RADIO PORT'))
        for i, (name, genre) in enumerate((('NIGHT DRIVE FM', 'SYNTHWAVE'), ('NEON RAIN', 'AMBIENT'),
                                            ('DEEP STATIC', 'TECHNO'))):
            y = 50 + i * 22
            playing = i == 1
            if playing:
                cr.set_source_rgba(*rgb(t['accent']), .10)
                cr.rectangle(16, y - 15, pw - 32, 21)
                cr.fill()
            k.text(cr, name, 24, y, 13, k.accent if playing else k.text_col, bold=True, font='Rajdhani',
                   alpha=1 if playing else .75)
            k.label(cr, genre, pw - 24, y, col=k.secondary if playing else None, align='right')
        cr.restore()

    def panel(self, cr, k, theme, x, y, w, h, t):
        cr.save()
        cr.translate(x, y)
        theme.path(cr, .5, .5, w - 1, h - 1, 16)
        cr.set_source_rgba(*rgb(t['background']), t['opacity'])
        cr.fill_preserve()
        cr.set_source_rgba(*rgb(t['secondary']), .22)
        cr.set_line_width(1)
        cr.stroke()
        cr.set_source_rgba(*rgb(t['accent']), .9)
        cr.set_line_width(2)
        theme.corner(cr, w, h)
        cr.stroke()
        cr.restore()


class Studio(Gtk.Window):
    def __init__(self, start=None):
        super().__init__(title='Night City · Theme Studio')
        self.set_default_size(1020, 680)
        self.connect('destroy', Gtk.main_quit)
        self.themes = load_themes()
        cur = current()
        base = self.themes.get(start) if start else None
        base = base or self.themes.get(cur.get('id')) or (cur if cur.get('accent') else BLANK)
        self.t = json.loads(json.dumps(base))
        self.t.setdefault('auto_wallpaper', True)
        self.loading = False
        self.controls = {}

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.add(root)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_width(520)
        root.pack_start(scroll, True, True, 0)
        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=20)
        scroll.add(form)
        self.preview = Preview(self)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=12)
        side.pack_start(self.preview, True, True, 0)
        root.pack_start(side, False, False, 0)

        title = Gtk.Label(xalign=0)
        title.set_markup('<span size="x-large" weight="bold">Theme Studio</span>')
        form.pack_start(title, False, False, 0)
        start_row = Gtk.Box(spacing=8)
        start_row.pack_start(Gtk.Label(label='Start from'), False, False, 0)
        self.start = Gtk.ComboBoxText()
        self.start.append('', '— keep editing —')
        for tid, th in self.themes.items():
            self.start.append(tid, th['name'])
        self.start.set_active_id('')
        self.start.connect('changed', self.on_start)
        start_row.pack_start(self.start, True, True, 0)
        form.pack_start(start_row, False, False, 0)

        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        form.pack_start(self.section('Name'), False, False, 0)
        form.pack_start(grid, False, False, 0)
        self.name = Gtk.Entry()
        self.name.connect('changed', self.on_name)
        self.ident = Gtk.Label(xalign=0)
        self.ident.get_style_context().add_class('dim-label')
        self.desc = Gtk.Entry()
        self.desc.connect('changed', lambda e: self.set('description', e.get_text()))
        grid.attach(Gtk.Label(label='Name', xalign=0), 0, 0, 1, 1)
        grid.attach(self.name, 1, 0, 1, 1)
        grid.attach(self.ident, 1, 1, 1, 1)
        grid.attach(Gtk.Label(label='Description', xalign=0), 0, 2, 1, 1)
        grid.attach(self.desc, 1, 2, 1, 1)
        self.name.set_hexpand(True)

        form.pack_start(self.section('Colours'), False, False, 0)
        colours = Gtk.Grid(column_spacing=12, row_spacing=6)
        for i, (role, label, hint) in enumerate(ROLES):
            b = Gtk.ColorButton()
            b.connect('color-set', self.on_colour, role)
            self.controls[role] = b
            colours.attach(b, 0, i, 1, 1)
            colours.attach(Gtk.Label(label=label, xalign=0), 1, i, 1, 1)
            h = Gtk.Label(label=hint, xalign=0)
            h.get_style_context().add_class('dim-label')
            colours.attach(h, 2, i, 1, 1)
        form.pack_start(colours, False, False, 0)
        derive = Gtk.Button(label='Derive the two fills from background + accent')
        derive.connect('clicked', self.on_derive)
        form.pack_start(derive, False, False, 0)

        form.pack_start(self.section('Shape'), False, False, 0)
        shape = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.corners = Gtk.ComboBoxText()
        for c, label in (('cut', 'Cut corners'), ('round', 'Rounded'), ('square', 'Square')):
            self.corners.append(c, label)
        self.corners.connect('changed', lambda c: self.set('corners', c.get_active_id()))
        self.radius = Gtk.SpinButton.new_with_range(0, 48, 1)
        self.radius.connect('value-changed', lambda s: self.set('radius', int(s.get_value())))
        self.opacity = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, .3, 1, .01)
        self.opacity.set_digits(2)
        self.opacity.set_hexpand(True)
        self.opacity.connect('value-changed', lambda s: self.set('opacity', round(s.get_value(), 2)))
        self.mode = Gtk.ComboBoxText()
        self.mode.append('', 'Keep the current mode')
        for vid, v in VIBES.items():
            self.mode.append(vid, v['name'].title())
        self.mode.connect('changed', self.on_mode)
        for i, (label, w) in enumerate((('Corners', self.corners), ('Radius (rounded)', self.radius),
                                        ('Panel opacity', self.opacity), ('Mode', self.mode))):
            shape.attach(Gtk.Label(label=label, xalign=0), 0, i, 1, 1)
            shape.attach(w, 1, i, 1, 1)
        form.pack_start(shape, False, False, 0)

        form.pack_start(self.section('Wallpaper'), False, False, 0)
        self.auto = Gtk.CheckButton(label='Apply this theme\'s wallpaper to every screen')
        self.auto.connect('toggled', lambda b: self.set('auto_wallpaper', b.get_active()))
        form.pack_start(self.auto, False, False, 0)
        self.walls = {}
        for orientation, label in (('portrait', 'Tall screens'), ('landscape', 'Wide screens')):
            box = Gtk.Grid(column_spacing=8, row_spacing=4)
            box.attach(Gtk.Label(label=label, xalign=0), 0, 0, 1, 1)
            pick = Gtk.Button(label='Choose image…')
            pick.connect('clicked', self.on_pick, orientation)
            url = Gtk.Entry(placeholder_text='…or paste an image link (https://…)')
            url.set_hexpand(True)
            url.connect('changed', self.on_url, orientation)
            clear = Gtk.Button(label='Clear')
            clear.connect('clicked', self.on_clear, orientation)
            bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, .3, 1.2, .01)
            bright.set_digits(2)
            bright.connect('value-changed', self.on_bright, orientation)
            where = Gtk.Label(xalign=0, ellipsize=3)
            where.get_style_context().add_class('dim-label')
            box.attach(pick, 1, 0, 1, 1)
            box.attach(clear, 2, 0, 1, 1)
            box.attach(url, 0, 1, 3, 1)
            box.attach(where, 0, 2, 3, 1)
            box.attach(Gtk.Label(label='Brightness', xalign=0), 0, 3, 1, 1)
            box.attach(bright, 1, 3, 2, 1)
            self.walls[orientation] = {'url': url, 'bright': bright, 'where': where}
            form.pack_start(box, False, False, 0)
        hint = Gtk.Label(xalign=0, wrap=True,
                         label='One image is enough: it is used on every screen. Links are downloaded once '
                               'and cached. Darker portrait images keep the HUD readable.')
        hint.get_style_context().add_class('dim-label')
        form.pack_start(hint, False, False, 0)

        actions = Gtk.Box(spacing=8)
        for label, cb in (('Import…', self.on_import), ('Export…', self.on_export)):
            b = Gtk.Button(label=label)
            b.connect('clicked', cb)
            actions.pack_start(b, False, False, 0)
        apply = Gtk.Button(label='Save & apply')
        apply.get_style_context().add_class('suggested-action')
        apply.connect('clicked', self.on_save, True)
        save = Gtk.Button(label='Save')
        save.connect('clicked', self.on_save, False)
        actions.pack_end(apply, False, False, 0)
        actions.pack_end(save, False, False, 0)
        form.pack_start(actions, False, False, 8)
        self.status = Gtk.Label(xalign=0, wrap=True, selectable=True)
        form.pack_start(self.status, False, False, 0)
        self.fill()

    # ---- form <-> theme
    def section(self, text):
        label = Gtk.Label(xalign=0)
        label.set_markup('<b>%s</b>' % GLib.markup_escape_text(text))
        label.set_margin_top(8)
        return label

    def fill(self):
        self.loading = True
        t = self.t
        self.name.set_text(t['name'])
        self.desc.set_text(t.get('description', ''))
        self.ident.set_text('file: themes/%s.json' % t['id'])
        for role, *_ in ROLES:
            c = Gdk.RGBA()
            c.parse(t.get(role) or '#000000')
            self.controls[role].set_rgba(c)
        self.corners.set_active_id(t['corners'])
        self.radius.set_value(t['radius'])
        self.opacity.set_value(t['opacity'])
        self.mode.set_active_id(t.get('vibe', ''))
        self.auto.set_active(t.get('auto_wallpaper', True))
        for o, w in self.walls.items():
            rec = (t.get('wallpapers') or {}).get(o) or {}
            w['url'].set_text(rec.get('url', ''))
            w['bright'].set_value(float(rec.get('brightness', .68 if o == 'portrait' else .9)))
            w['where'].set_text(('file: ' + rec['file']) if rec.get('file') else ('' if rec.get('url') else 'no image'))
        self.loading = False
        self.preview.queue_draw()

    def set(self, key, value):
        if self.loading:
            return
        self.t[key] = value
        self.preview.queue_draw()

    def wall(self, o):
        return self.t.setdefault('wallpapers', {}).setdefault(o, {})

    def on_start(self, combo):
        tid = combo.get_active_id()
        if tid:
            self.t = json.loads(json.dumps(self.themes[tid]))
            self.preview.thumb.clear()
            self.fill()

    def on_name(self, entry):
        if self.loading:
            return
        self.t['name'] = entry.get_text()
        self.t['id'] = slug(entry.get_text())
        self.ident.set_text('file: themes/%s.json%s' % (self.t['id'], '  (replaces the existing one)'
                                                            if self.t['id'] in self.themes else ''))
        self.preview.queue_draw()

    def on_colour(self, button, role):
        self.set(role, hexof(button.get_rgba()))

    def on_derive(self, _b):
        self.t['active_fill'] = mix(self.t['background'], self.t['accent'], .22)
        self.t['hover_fill'] = mix(self.t['background'], self.t['text'], .06)
        self.fill()

    def on_mode(self, combo):
        if self.loading:
            return
        if combo.get_active_id():
            self.t['vibe'] = combo.get_active_id()
        else:
            self.t.pop('vibe', None)
        self.preview.queue_draw()

    def on_pick(self, _b, o):
        d = Gtk.FileChooserDialog(title='Choose a wallpaper', parent=self, action=Gtk.FileChooserAction.OPEN)
        d.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Choose', Gtk.ResponseType.ACCEPT)
        f = Gtk.FileFilter()
        f.add_pixbuf_formats()
        f.set_name('Images')
        d.add_filter(f)
        if d.run() == Gtk.ResponseType.ACCEPT:
            path = d.get_filename()
            home = str(Path.home())
            rec = self.wall(o)
            rec.pop('url', None)
            rec['file'] = '~' + path[len(home):] if path.startswith(home + os.sep) else path
            self.preview.thumb.clear()
            self.fill()
        d.destroy()

    def on_url(self, entry, o):
        if self.loading:
            return
        rec = self.wall(o)
        url = entry.get_text().strip()
        if url:
            rec.pop('file', None)
            rec['url'] = url
            self.walls[o]['where'].set_text('downloaded when you apply the theme')
        else:
            rec.pop('url', None)
        self.preview.thumb.clear()
        self.preview.queue_draw()

    def on_clear(self, _b, o):
        (self.t.get('wallpapers') or {}).pop(o, None)
        self.preview.thumb.clear()
        self.fill()

    def on_bright(self, scale, o):
        if self.loading:
            return
        self.wall(o)['brightness'] = round(scale.get_value(), 2)
        self.preview.thumb.clear()
        self.preview.queue_draw()

    # ---- files
    def clean(self):
        t = dict(self.t)
        walls = {o: {k: v for k, v in w.items() if v not in (None, '')}
                 for o, w in (t.get('wallpapers') or {}).items() if w.get('file') or w.get('url')}
        if walls:
            t['wallpapers'] = walls
        else:
            t.pop('wallpapers', None)
        return validate(t)

    def on_save(self, _b, apply):
        try:
            t = self.clean()
        except (ValueError, KeyError) as e:
            return self.say('Not saved: %s' % e, True)
        THEMES.mkdir(parents=True, exist_ok=True)
        path = THEMES / ('%s.json' % t['id'])
        path.write_text(json.dumps(t, indent=2, ensure_ascii=False) + '\n')
        self.themes[t['id']] = t
        if not apply:
            return self.say('Saved %s. It is in the THEME picker now.' % path.name)
        self.say('Applying %s…' % t['name'])

        def run():
            r = subprocess.run([sys.executable, str(HERE / 'switcher.py'), t['id']], capture_output=True, text=True)
            msg = (r.stdout if r.returncode == 0 else r.stderr).strip().splitlines()
            GLib.idle_add(self.say, msg[-1] if msg else 'Done', r.returncode != 0)
        threading.Thread(target=run, daemon=True).start()

    def on_export(self, _b):
        try:
            t = self.clean()
        except (ValueError, KeyError) as e:
            return self.say('Cannot export: %s' % e, True)
        d = Gtk.FileChooserDialog(title='Export theme', parent=self, action=Gtk.FileChooserAction.SAVE)
        d.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Export', Gtk.ResponseType.ACCEPT)
        d.set_current_name('%s.json' % t['id'])
        d.set_do_overwrite_confirmation(True)
        if d.run() == Gtk.ResponseType.ACCEPT:
            Path(d.get_filename()).write_text(json.dumps(t, indent=2, ensure_ascii=False) + '\n')
            self.say('Exported to %s' % Path(d.get_filename()).name)
        d.destroy()

    def on_import(self, _b):
        d = Gtk.FileChooserDialog(title='Import a theme', parent=self, action=Gtk.FileChooserAction.OPEN)
        d.add_buttons('Cancel', Gtk.ResponseType.CANCEL, 'Import', Gtk.ResponseType.ACCEPT)
        f = Gtk.FileFilter()
        f.add_pattern('*.json')
        f.set_name('Theme files')
        d.add_filter(f)
        if d.run() == Gtk.ResponseType.ACCEPT:
            try:
                self.t = validate(json.loads(Path(d.get_filename()).read_text()))
                self.preview.thumb.clear()
                self.fill()
                self.say('Imported %s. Save to keep it.' % self.t['name'])
            except (OSError, ValueError, KeyError, TypeError) as e:
                self.say('Not a valid theme file: %s' % e, True)
        d.destroy()

    def say(self, text, error=False):
        self.status.set_markup('<span foreground="%s">%s</span>' % ('#ff6b6b' if error else '#8fd694',
                                                                     GLib.markup_escape_text(text)))
        return False


def main():
    if '--render' in sys.argv:                       # a screenshot of the window, for docs and checks
        out = sys.argv[sys.argv.index('--render') + 1]
        start = next((a for a in sys.argv[1:] if not a.startswith('--') and a != out), None)
        w = Studio(start)
        w.show_all()

        def shot():
            win = w.get_window()
            pb = Gdk.pixbuf_get_from_window(win, 0, 0, win.get_width(), win.get_height())
            pb.savev(out, 'png', [], [])
            Gtk.main_quit()
            return False
        GLib.timeout_add(900, shot)
        Gtk.main()
        return
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    Studio(args[0] if args else None).show_all()
    Gtk.main()


if __name__ == '__main__':
    main()

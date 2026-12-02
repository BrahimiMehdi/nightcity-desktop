#!/usr/bin/env python3
"""Night City "RADIO PORT" — a Cyberpunk 2077 style radio for the portrait screen.

A transparent desktop card (same look as the conky HUD / AI LINK panel) listing
real internet stations, each paired with the in-game Night City station it
sounds like (the name shown is the real stream; each row carries a drawn monogram).
Playback is GStreamer (playbin); live track titles come from the streams' ICY
tags. The radio also registers as an MPRIS player ("nightcity-radio") so the
music deck, media keys and playerctl see it, with a generated station "cover"
(in-game logo + real name) as album art.

Mouse:  click a station = tune in / click it again = stop, click ON AIR = stop /
        resume, wheel over the list = scroll it (or drag the scrollbar),
        wheel elsewhere = volume, click VOL meter = set volume.
Flags:  --render out.png [--play N] [--hover N] [--level 0..1] [--mode M]
        draw one frame to a PNG and exit.
State:  ~/.config/nightcity/radio.json (last station by stream URL + volume;
        never autoplays). The old {"last": index} format is still understood.
Icons:  icons/<key>.png (white-on-alpha logos from the Cyberpunk wiki), used on the
        generated station cover; the list rows draw monograms instead.
"""
import hashlib
import json
import math
import os
import random
import sys
import time
import unicodedata
from urllib.parse import urlsplit

import cairo
import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('Gst', '1.0')
from gi.repository import Gdk, Gio, GLib, Gst, Gtk  # noqa: E402

HOME = os.path.expanduser('~')
STATE = os.path.join(HOME, '.config', 'nightcity', 'radio.json')
ART_DIR = os.path.join(HOME, '.cache', 'nightcity', 'radio')

# native size; the layout (nightcity_layout.py) decides where on which monitor it sits
X, Y, W, H = 64, 1296, 464, 316

ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'icons')

# in-game counterparts: key -> (frequency, name, icon file stem)
INGAME = {
    'pacific': ('88.9', 'PACIFIC DREAMS', 'pacific-dreams'),
    'vexel': ('89.3', 'VEXELSTROM', 'vexelstrom'),
    'growl': ('89.7', 'GROWL FM', 'growl'),
    'royal': ('91.9', 'ROYAL BLUE', 'royal-blue'),
    'night': ('92.9', 'NIGHT FM', 'night'),
    'samizdat': ('95.2', 'SAMIZDAT', 'samizdat'),
    'ritual': ('96.1', 'RITUAL FM', 'ritual'),
    'bodyheat': ('98.7', 'BODY HEAT', 'body-heat'),
    'dirge': ('101.9', 'THE DIRGE', 'dirge'),
    'pebkac': ('103.5', 'PEBKAC', 'pebkac'),
    'principales': ('106.9', '30 PRINCIPALES', '30-principales'),
    'morro': ('107.3', 'MORRO ROCK', 'morro-rock'),
    'darkstar': ('107.5', 'DARK STAR', 'dark-star'),
}

# (real station name, genre, stream url, in-game match), sorted by in-game dial.
# Static on purpose: no runtime directory lookups. HTTPS only (tune() refuses
# anything else); every entry was checked to play and to stay on https when
# following redirects.
STATIONS = [
    ('CHILLSYNTH', 'CHILLWAVE', 'https://stream.nightride.fm/chillsynth.mp3', 'pacific'),
    ('RECORD AMBIENT', 'AMBIENT', 'https://radiorecord.hostingradio.ru/ambient96.aacp', 'pacific'),
    ('ROCK ANTENNE PUNK', 'PUNK ROCK', 'https://s6-webradio.rockantenne.de/punkrock/stream/mp3', 'vexel'),
    ('ESOTERICA S5', 'SYNTH-ROCK', 'https://esoterica.servemp3.com:444/listen/synthwave_electronicrock/radio.mp3', 'vexel'),
    ('BOB! ALTERNATIVE', 'ALT ROCK', 'https://streams.radiobob.de/bob-alternative/mp3-192/streams.radiobob.de/', 'growl'),
    ('ROCK ANTENNE INDIE', 'INDIE ROCK', 'https://stream.rockantenne.de/indie/stream/mp3', 'growl'),
    ('JAZZ RADIO LOUNGE', 'JAZZ LOUNGE', 'https://jazzlounge.ice.infomaniak.ch/jazzlounge-high.aac', 'royal'),
    ('BRISTOL SOUND', 'TRIP-HOP', 'https://thebristolsoundwebradio.stream.laut.fm/thebristolsoundwebradio', 'royal'),
    ('NIGHTRIDE FM', 'SYNTHWAVE', 'https://stream.nightride.fm/nightride.mp3', 'night'),
    ('ELECTROZOMBIES', 'SYNTHPOP', 'https://electrozombies.stream.laut.fm/electrozombies', 'night'),
    ('REKT NETWORK', 'RETROWAVE', 'https://stream.rekt.network/rekt.ogg', 'night'),
    ('1LIVE RNB', 'R&B / HIP-HOP', 'https://wdr-1live-hiphoprnb.icecast.wdr.de/wdr/1live/hiphoprnb/mp3/128/stream.mp3', 'night'),
    ('RECORD DREAM POP', 'ELECTROPOP', 'https://radiorecord.hostingradio.ru/dreampop96.aacp', 'night'),
    ('0N K-POP', 'K-POP', 'https://0n-kpop.radionetz.de/0n-kpop.mp3', 'night'),
    ('LAUT.FM HARDCORE', 'HARDCORE PUNK', 'https://hardcore.stream.laut.fm/hardcore', 'samizdat'),
    ('LAUT.FM POSTPUNK', 'POST-PUNK', 'https://postpunk.stream.laut.fm/postpunk', 'samizdat'),
    ('0N GOTHIC', 'DARKWAVE / EBM', 'https://0n-gothic.radionetz.de/0n-gothic.mp3', 'ritual'),
    ('EBSM', 'INDUSTRIAL / EBM', 'https://stream.nightride.fm/ebsm.mp3', 'ritual'),
    ('LAUT.FM INDUSTRIAL', 'INDUSTRIAL ROCK', 'https://industrial.stream.laut.fm/industrial', 'ritual'),
    ('LAUT.FM DARKWAVE', 'COLDWAVE', 'https://darkwave.stream.laut.fm/darkwave', 'ritual'),
    ('LAUT.FM EBM', 'EBM / FUTUREPOP', 'https://ebm.stream.laut.fm/ebm', 'ritual'),
    ('I LOVE RAP', 'HIP-HOP / TRAP', 'https://ilm.stream12.radiohost.de/ilm_iloveusonlyrapradio_mp3-192', 'bodyheat'),
    ('CAPITAL XTRA', 'UK RAP / GRIME', 'https://media-ssl.musicradio.com/CapitalXTRANationalMP3', 'bodyheat'),
    ('RECORD RAP CLASSICS', 'BOOM BAP', 'https://radiorecord.hostingradio.ru/rapclassics96.aacp', 'bodyheat'),
    ('RECORD PHONK', 'PHONK', 'https://radiorecord.hostingradio.ru/phonk96.aacp', 'dirge'),
    ('BADRADIO', 'MEMPHIS PHONK', 'https://s2.radio.co/s2b2b68744/listen', 'dirge'),
    ('YAMMAT STREET SPITTA', 'UNDERGROUND RAP', 'https://stream.yammat.fm/listen/street_spitta/radio.mp3', 'dirge'),
    ('ESOTERICA S2', 'CYBERPUNK BASS', 'https://esoterica.servemp3.com:444/listen/darkbasshouse_cyberpunk_hybridtrap/radio.mp3', 'pebkac'),
    ('RECORD LIQUID FUNK', 'LIQUID DNB', 'https://radiorecord.hostingradio.ru/liquidfunk96.aacp', 'pebkac'),
    ('LATINA REGGAETON', 'REGGAETON', 'https://latinareggaeton.ice.infomaniak.ch/latinareggaeton.mp3', 'principales'),
    ('BOB! NU METAL', 'NU METAL', 'https://streams.radiobob.de/numetal/mp3-192/', 'morro'),
    ('BOB! METALCORE', 'METALCORE', 'https://streams.radiobob.de/metalcore/mp3-192/streams.radiobob.de/', 'morro'),
    ('J-ROCK POWERPLAY', 'J-ROCK', 'https://kathy.torontocast.com:3340/', 'morro'),
    ('DARKSYNTH', 'DARKSYNTH', 'https://stream.nightride.fm/darksynth.mp3', 'darkstar'),
    ('FLUXFM TECHNO', 'DARK TECHNO', 'https://fluxmusic.api.radiosphere.io/channels/techno-underground/stream.mp3?quality=10', 'darkstar'),
]
URLS = [st[2] for st in STATIONS]
ONLINE = list(STATIONS)

# ---- offline library: one folder per in-game station, e.g. ~/Music/Night City Radio/98.7 Body Heat
LOCAL_ROOT = os.path.join(HOME, 'Music', 'Night City Radio')
AUDIO_EXT = ('.mp3', '.flac', '.ogg', '.oga', '.opus', '.m4a', '.aac', '.wav')
LOCAL_DIRS = {k: '%s %s' % (v[0], v[1].title().replace('Fm', 'FM')) for k, v in INGAME.items()}
MODES = ('ALL', 'LOCAL', 'NET')     # ALL = local stations that have music + online; LOCAL = no network


def scan_local(key):
    """Audio files for one local station. Only regular files that really live inside
    LOCAL_ROOT are accepted (symlinks pointing elsewhere are ignored)."""
    root = os.path.realpath(LOCAL_ROOT)
    base = os.path.join(LOCAL_ROOT, LOCAL_DIRS[key])
    out = []
    for dirpath, _dirs, files in os.walk(base, followlinks=False):
        for f in files:
            if f.lower().endswith(AUDIO_EXT):
                full = os.path.realpath(os.path.join(dirpath, f))
                if full.startswith(root + os.sep) and os.path.isfile(full):
                    out.append(full)
    return sorted(out)


def local_stations(include_empty):
    st = []
    for key in LOCAL_DIRS:
        freq, game, _stem = INGAME[key]
        n = len(scan_local(key))
        if n or include_empty:
            st.append((game, ('LOCAL · %d TRACKS' % n) if n else 'EMPTY · ADD MUSIC', 'local:' + key, key))
    return st


def rebuild_stations(mode):
    """Refill STATIONS/URLS in place for the chosen mode."""
    new = []
    if mode in ('ALL', 'LOCAL'):
        new += local_stations(include_empty=(mode == 'LOCAL'))
    if mode in ('ALL', 'NET'):
        new += ONLINE
    STATIONS[:] = new
    URLS[:] = [st[2] for st in new]


def ensure_local_dirs():
    try:
        for d in LOCAL_DIRS.values():
            os.makedirs(os.path.join(LOCAL_ROOT, d), exist_ok=True)
        readme = os.path.join(LOCAL_ROOT, 'README.txt')
        if not os.path.exists(readme):
            open(readme, 'w').write(
                os.path.basename(LOCAL_ROOT) + ' - offline stations\n\n'
                'Each folder is a station. Drop audio files (mp3, flac, ogg, opus, m4a, wav) into the\n'
                'folder of the station they belong to; sub-folders (albums) are fine.\n'
                'The radio picks them up within a minute. Switch the radio header to LOCAL to\n'
                'play only these (no internet), or ALL to mix them with the online stations.\n')
    except OSError:
        pass       # read-only sandbox: folders are created by the setup instead


# ---- dials: a preset's vibe can bring its own stations (VIBES in nightcity_theme.py).
# Clair Obscur trades the Night City dial for an orchestra: classical streams, grouped by
# the places of the Continent they sound like. Its "logo" is a roman numeral (stem None).
CLAIR_INGAME = {
    'lumiere': ('I', 'LUMIÈRE', None),
    'sanctuary': ('II', 'ANCIENT SANCTUARY', None),
    'waters': ('III', 'FLYING WATERS', None),
    'sirene': ('IV', 'SIRÈNE', None),
    'monolith': ('V', 'THE MONOLITH', None),
    'manor': ('VI', 'THE MANOR', None),
    'visages': ('VII', 'VISAGES', None),
    'gestral': ('VIII', 'GESTRAL VILLAGE', None),
    'nest': ('IX', "ESQUIE'S NEST", None),
}
# Same rules as STATIONS: static, https only, each one checked to play from here.
CLAIR_STATIONS = [
    ('FRANCE MUSIQUE', 'CLASSIQUE', 'https://icecast.radiofrance.fr/francemusique-hifi.aac', 'lumiere'),
    ('RADIO CLASSIQUE', 'CLASSIQUE', 'https://radioclassique.ice.infomaniak.ch/radioclassique-high.mp3', 'lumiere'),
    ('RADIO SWISS CLASSIC', 'CLASSICAL', 'https://stream.srg-ssr.ch/srgssr/rsc_fr/mp3/128', 'lumiere'),
    ('BR-KLASSIK', 'CLASSICAL', 'https://dispatcher.rndfnk.com/br/brklassik/live/mp3/high', 'lumiere'),
    ('CLASSIC FM', 'CLASSICAL', 'https://media-ssl.musicradio.com/ClassicFMMP3', 'lumiere'),
    ('FM LA BAROQUE', 'BAROQUE', 'https://icecast.radiofrance.fr/francemusiquebaroque-hifi.aac', 'sanctuary'),
    ('MUSIQ3 BAROQUE', 'BAROQUE', 'https://radios.rtbf.be/wr-m3-baroque-128.mp3', 'sanctuary'),
    ('CONCERTZENDER OUD', 'EARLY MUSIC', 'https://streams.greenhost.nl:8006/oudemuziek', 'sanctuary'),
    ('ANCIENT FM', 'MEDIEVAL', 'https://mediaserv73.live-streams.nl:18058/stream', 'sanctuary'),
    ('FM PIANO ZEN', 'PIANO ZEN', 'https://icecast.radiofrance.fr/francemusiquepianozen-hifi.aac', 'waters'),
    ('YC PEACEFUL PIANO', 'SOLO PIANO', 'https://peacefulpiano.stream.publicradio.org/peacefulpiano.mp3', 'waters'),
    ('KLASSIK RADIO PIANO', 'PIANO', 'https://stream.klassikradio.de/piano/mp3-192/', 'waters'),
    ('EPIC PIANO CHOPIN', 'CHOPIN', 'https://stream.epic-piano.com/chopin', 'waters'),
    ('FM OPÉRA', 'OPERA', 'https://icecast.radiofrance.fr/francemusiqueopera-hifi.aac', 'sirene'),
    ('WQXR OPERAVORE', 'OPERA', 'https://opera-stream.wqxr.org/operavore', 'sirene'),
    ('KLASSIK RADIO OPER', 'OPERA', 'https://stream.klassikradio.de/opera/mp3-192/', 'sirene'),
    ('YC CHORAL', 'CHORAL', 'https://choral.stream.publicradio.org/choral.mp3', 'sirene'),
    ('FM CONCERTS', 'LIVE CONCERTS', 'https://icecast.radiofrance.fr/francemusiqueconcertsradiofrance-hifi.aac', 'monolith'),
    ('MUSIQ3 ROMANTIQUE', 'ROMANTIC', 'https://radios.rtbf.be/wr-m3-romantique-128.mp3', 'monolith'),
    ('EPIC ORCHESTRAL', 'ORCHESTRAL', 'https://stream.epic-classical.com/classical-orchestral', 'monolith'),
    ('YC CHAMBER MUSIC', 'CHAMBER MUSIC', 'https://chambermusic.stream.publicradio.org/chambermusic.mp3', 'manor'),
    ('181.FM GUITAR', 'CLASSICAL GUITAR', 'https://listen.181fm.com/181-classicalguitar_128k.mp3', 'manor'),
    ('EPIC VIOLIN', 'VIOLIN', 'https://stream.epic-classical.com/classical-violin', 'manor'),
    ('FM LA CONTEMPORAINE', 'CONTEMPORARY', 'https://icecast.radiofrance.fr/francemusiquelacontemporaine-hifi.aac', 'visages'),
    ('WQXR NEW SOUNDS', 'NEW MUSIC', 'https://q2stream.wqxr.org/q2', 'visages'),
    ('KR NEW CLASSICS', 'NEO-CLASSICAL', 'https://stream.klassikradio.de/newclassics/mp3-192/', 'visages'),
    ('EPIC MODERN', 'MODERN CLASSICAL', 'https://stream.epic-classical.com/modern-classical', 'visages'),
    ('FM FILMS', 'FILM SCORES', 'https://icecast.radiofrance.fr/francemusiquelabo-hifi.aac', 'gestral'),
    ('KLASSIK RADIO GAMES', 'GAME SCORES', 'https://stream.klassikradio.de/games/mp3-192/', 'gestral'),
    ('KLASSIK RADIO MOVIE', 'FILM SCORES', 'https://live.streams.klassikradio.de/klassikradio-movie/stream/mp3', 'gestral'),
    ('CLASSIC FM MOVIES', 'FILM SCORES', 'https://media-ssl.musicradio.com/ClassicFMMoviesMP3', 'gestral'),
    ('CLASSIC FM CALM', 'CALM CLASSICAL', 'https://media-ssl.musicradio.com/ClassicFMCalmMP3', 'nest'),
    ('YC RELAX', 'RELAXING', 'https://relax.stream.publicradio.org/relax.mp3', 'nest'),
    ('KLASSIK DREAMS', 'DREAMY CLASSICAL', 'https://stream.klassikradio.de/dreams/mp3-192/', 'nest'),
    ('EPIC CLASSICAL SLEEP', 'SLEEP', 'https://stream.epic-classical.com/classical-music-for-sleep', 'nest'),
]
DIALS = {
    'nightcity': {'ingame': dict(INGAME), 'online': list(ONLINE), 'root': LOCAL_ROOT, 'dirs': dict(LOCAL_DIRS)},
    'clair-obscur': {'ingame': CLAIR_INGAME, 'online': CLAIR_STATIONS,
                     'root': os.path.join(HOME, 'Music', 'Clair Obscur'),
                     'dirs': {k: '%s %s' % (v[0], v[1].title().replace("'S", "'s")) for k, v in CLAIR_INGAME.items()}},
}
GUEST = []      # the stream still playing from the previous dial: it keeps its row until another is tuned


def set_dial(vibe, guest=None):
    """Swap the station tables in place for a vibe. `guest` is a playing online station to carry over."""
    global LOCAL_ROOT
    dial = DIALS.get(vibe, DIALS['nightcity'])
    INGAME.clear()
    INGAME.update(dial['ingame'])
    GUEST[:] = []
    if guest and not guest[2].startswith('local:') and guest[2] not in [st[2] for st in dial['online']]:
        for other in DIALS.values():
            if guest[3] in other['ingame']:
                INGAME.setdefault(guest[3], other['ingame'][guest[3]])
                GUEST.append(guest)
                break
    ONLINE[:] = GUEST + list(dial['online'])
    LOCAL_ROOT = dial['root']
    LOCAL_DIRS.clear()
    LOCAL_DIRS.update(dial['dirs'])
    ensure_local_dirs()


# v1 stored the last station as an index into this list
LEGACY_URLS = [
    'https://stream.nightride.fm/nightride.mp3', 'https://stream.nightride.fm/darksynth.mp3',
    'https://stream.nightride.fm/chillsynth.mp3', 'https://stream.nightride.fm/datawave.mp3',
    'https://stream.nightride.fm/spacesynth.mp3', 'https://stream.nightride.fm/horrorsynth.mp3',
    'https://stream.nightride.fm/ebsm.mp3', 'http://79.120.12.130:8000/cyberpunk',
    'https://stream.rekt.network/rekt.ogg',
]

# playbin: decode audio only (never video/subtitle decoders), software volume
GST_PLAY_FLAG_AUDIO, GST_PLAY_FLAG_SOFT_VOLUME = 0x2, 0x10
PLAY_FLAGS = GST_PLAY_FLAG_AUDIO | GST_PLAY_FLAG_SOFT_VOLUME
TITLE_MAX = 200
TUNE_TIMEOUT = 25                  # seconds a stream may take to start before it counts as lost
RETRY_DELAYS = (3, 5, 10, 20, 30)  # reconnect back-off (s); the last one repeats


def safe_uri(uri):
    """Only https stream URIs may reach playbin."""
    try:
        u = urlsplit(uri)
    except ValueError:
        return False
    if u.scheme == 'file':
        path = os.path.realpath(Gst.uri_get_location(uri) or '')
        return path.startswith(os.path.realpath(LOCAL_ROOT) + os.sep)
    return u.scheme == 'https' and bool(u.hostname)


def clean_title(s):
    """ICY titles are untrusted: drop control/format chars (tabs and newlines too,
    the deck parses tab-separated playerctl output), squeeze spaces, cap length."""
    s = ''.join(' ' if c.isspace() else c for c in s
                if c.isspace() or unicodedata.category(c) not in ('Cc', 'Cf', 'Cs', 'Co', 'Cn'))
    return ' '.join(s.split())[:TITLE_MAX]

RED = (1.00, 0.165, 0.302)
TEAL = (0.176, 0.886, 0.902)
INK = (0.051, 0.059, 0.102)
TXT = (0.902, 0.914, 0.949)
DIM = (0.42, 0.44, 0.54)
FONT = 'Rajdhani'
MONO = 'JetBrainsMono Nerd Font'

# Layout on a 4 px rhythm: content runs from x=24 to W-24; the list keeps a gutter on the
# right for its scrollbar, so row content ends at LIST_R and the row plate at LIST_R + 8.
EDGE = 24
LIST_Y, ROW_H = 72, 20
VISIBLE = 9                                 # rows shown at once; the list scrolls
LIST_H = VISIBLE * ROW_H                    # 72..252
LIST_R = W - 40                             # right edge of row content (genre, LIVE)
ROW_R = LIST_R + 8                          # right edge of the row plate (and of row hit-testing)
SBAR = (W - EDGE - 2, LIST_Y, 2, LIST_H)    # slim scrollbar: 2 px thumb, its 1 px track centred
MARK_W, MARK_H = 24, 16                     # monogram slot at the start of each row
NAME_X = EDGE + MARK_W + 8                  # station names start here
BTN = (W - EDGE - 96, 16, 96, 24)           # ON AIR / OFF button
MODE_BTN = (BTN[0] - 8 - 64, 16, 64, 24)    # ALL / LOCAL / NET source switch
FOOT_RULE, FOOT_Y = 264, 288                # footer rule and text baseline
VOL = (W - EDGE - 96, FOOT_Y - 6, 96, 4)    # volume meter (thin, kit look)
TITLE_BOX = (EDGE + 16, FOOT_Y - 14, VOL[0] - 40 - EDGE - 16 - 8, 20)   # now-playing title (marquee)
FRAME = {'marquee': False}                  # what the last frame needed animating


# ---------------------------------------------------------------- drawing
def rgba(cr, c, a=1.0):
    cr.set_source_rgba(c[0], c[1], c[2], a)


def text(cr, s, x, y, size, col, bold=False, align='left', font=FONT, alpha=1.0):
    font, size = _THEME.face(font, size)
    cr.select_font_face(font, cairo.FONT_SLANT_NORMAL,
                        cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(size)
    adv = cr.text_extents(s).x_advance
    if align == 'right':
        x -= adv
    elif align == 'center':
        x -= adv / 2
    rgba(cr, col, alpha)
    cr.move_to(x, y)
    cr.show_text(s)
    return adv


def chamfer(cr, x, y, w, h, c):
    return _THEME.path(cr, x, y, w, h, c)


_ICONS = {}


def icon(stem, row=True):
    """White-on-alpha logo surface (cached); None if the file is missing."""
    name = stem + ('-row' if row else '') + '.png'
    if name not in _ICONS:
        try:
            _ICONS[name] = cairo.ImageSurface.create_from_png(os.path.join(ICON_DIR, name))
        except (OSError, cairo.Error, MemoryError):
            _ICONS[name] = None
    return _ICONS[name]


def emblem(cr, key, x, y, w, h, col, alpha=1.0, row=True):
    """Draw the in-game station logo of `key`, tinted, centred in the box x,y,w,h.
    Falls back to a neon chamfered badge with the in-game frequency."""
    freq, _name, stem = INGAME[key]
    if stem is None:
        # no logo: the numeral of the programme, set like a chapter number
        size = h * (0.92 if row else 0.62) * (0.82 if len(freq) > 2 else 1)
        cx, base = x + w / 2, y + h / 2 + size * 0.36
        adv = text(cr, freq, cx, base, size, col, bold=True, align='center', font='Playfair Display', alpha=alpha)
        rgba(cr, col, alpha * 0.7)
        if row:
            for sx in (-1, 1):                  # a lozenge either side
                dx, dy = cx + sx * (adv / 2 + 6), y + h / 2
                cr.move_to(dx, dy - 2.5); cr.line_to(dx + 2.5, dy); cr.line_to(dx, dy + 2.5); cr.line_to(dx - 2.5, dy)
                cr.close_path()
                cr.fill()
        else:
            cr.set_line_width(1.5)
            cr.arc(cx, y + h / 2, min(w, h) / 2 - 2, 0, 2 * math.pi)
            cr.stroke()
        return
    surf = icon(stem, row) or icon(stem, not row)
    if surf is None:
        cr.save()
        chamfer(cr, x + 1.5, y + 1.5, w - 3, h - 3, min(w, h) * 0.3)
        rgba(cr, col, alpha * 0.9)
        cr.set_line_width(1.2 if row else 3)
        cr.stroke()
        size = h * 0.55
        text(cr, freq, x + w / 2, y + h / 2 + size * 0.36, size, col, bold=True,
             align='center', font=MONO, alpha=alpha)
        cr.restore()
        return
    iw, ih = surf.get_width(), surf.get_height()
    sc = min(w / iw, h / ih, 1.0 if row else 99.0)
    dw, dh = iw * sc, ih * sc
    ox, oy = x + (w - dw) / 2, y + (h - dh) / 2
    if sc == 1.0:                       # pre-scaled row icon: keep it on whole pixels
        ox, oy = round(ox), round(oy)
    cr.save()
    cr.translate(ox, oy)
    cr.scale(sc, sc)
    rgba(cr, col, alpha)
    pat = cairo.SurfacePattern(surf)
    pat.set_filter(cairo.FILTER_BEST if sc != 1.0 else cairo.FILTER_NEAREST)
    cr.mask(pat)
    cr.restore()


def initials(name):
    """One or two letters for a station's monogram: the first letters of its first two words,
    skipping network prefixes so RECORD PHONK reads P and LAUT.FM EBM reads E."""
    words = ''.join(c if c.isalnum() else ' ' for c in name.upper()).split()
    keep = [w for w in words if w not in ('THE', 'FM', 'LAUT', 'RECORD', 'RADIO')] or words
    return ''.join(w[0] for w in keep[:2]) or '?'


def monogram(cr, key, name, x, y, col, alpha, live=False):
    """The row's mark in the MARK_W x MARK_H slot at x,y. A numeral dial (Clair Obscur) sets its
    numeral like a chapter number; any other dial gets the station's initials in a small
    theme-cornered tile. Quiet in `col` at `alpha`; the playing row fills its tile."""
    if INGAME[key][2] is None:
        num, size = INGAME[key][0], 12
        while size > 8 and _measure(cr, num, size, 'Playfair Display') > MARK_W:
            size -= .5
        k.text(cr, num, x + MARK_W / 2, y + MARK_H / 2 + size * .36, size, col, bold=True,
               align='center', font='Playfair Display', alpha=alpha)
        return
    k.path(cr, x + .5, y + .5, MARK_W - 1, MARK_H - 1, 4)
    if live:
        rgba(cr, col, .16)
        cr.fill_preserve()
    rgba(cr, col, alpha * .7)
    cr.set_line_width(1)
    cr.stroke()
    k.text(cr, initials(name), x + MARK_W / 2, y + MARK_H / 2 + 3.6, 10, col, bold=True,
           align='center', font=FONT, alpha=alpha)


def _measure(cr, s, size, font):
    face, size = _THEME.face(font, size)
    cr.select_font_face(face, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(size)
    return cr.text_extents(s).x_advance


def eq_heights(t, level):
    """Four bar heights (px) for the live row's equaliser: the real cava level when there is
    one, a slow shimmer when there is not (no cava, or the radio is not what it hears)."""
    out = []
    for b in range(4):
        ph = .5 + .5 * math.sin(t * (4.1 + b * 1.7) + b * 1.9)
        if level > .02:
            v = min(1.0, level * 1.8) * (.4 + .6 * ph)
        else:
            v = .12 + .3 * ph
        out.append(2 + round(10 * v))
    return out


def draw(cr, st):
    """st: dict with playing(idx|None), hover, title, volume, t, status, btn_hover,
    scroll (index of the first visible row), level (audio 0..1)"""
    cx1, cy1, cx2, cy2 = cr.clip_extents()

    def shown(y0, y1):                      # does this band intersect what is being redrawn
        return y1 >= cy1 and y0 <= cy2

    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_rgba(0, 0, 0, 0)
    cr.paint()
    cr.set_operator(cairo.OPERATOR_OVER)

    chamfer(cr, 0.5, 0.5, W - 1, H - 1, 16)
    rgba(cr, INK, _THEME.alpha(0.80))
    cr.fill_preserve()
    rgba(cr, TEAL, 0.22)
    cr.set_line_width(1)
    cr.stroke()
    rgba(cr, RED, 0.9)
    cr.set_line_width(2)
    _THEME.corner(cr, W, H)
    cr.stroke()

    on = st['playing'] is not None
    t = st['t']

    # header: title, sub line, the two controls, the rule
    if shown(0, 68):
        k.head(cr, _THEME.label('RADIO PORT'), EDGE, 34)
        sub = '%s  ·  %d CH' % (_THEME.label('NIGHT CITY BROADCAST'), len(STATIONS))
        if st.get('mode') == 'LOCAL':
            sub = '%s  ·  %d CH' % (_THEME.label('OFFLINE  ·  LOCAL LIBRARY'), len(STATIONS))
        if st['status']:
            sub = st['status']
        k.text(cr, sub, EDGE, 52, 9, DIM, maxw=MODE_BTN[0] - 8 - EDGE)

        k.button(cr, *MODE_BTN, label=st.get('mode', 'ALL'),
                 state='hover' if st.get('mode_hover') else 'idle', size=12)
        k.button(cr, *BTN, label=_THEME.label('ON AIR') if on else _THEME.label('OFF'),
                 state='on' if on else ('hover' if st['btn_hover'] else 'idle'), icon='power', size=12)
        k.rule(cr, EDGE, 64, W - 2 * EDGE)

    if not STATIONS:
        k.text(cr, _THEME.label('NO STATIONS IN THIS MODE'), EDGE, LIST_Y + 16, 13, DIM, bold=True, font=FONT)

    # station list (VISIBLE rows, scrolled by st['scroll'])
    top = st.get('scroll', 0)
    cr.save()
    cr.rectangle(0, LIST_Y, W, LIST_H)
    cr.clip()
    for i in range(top, min(top + VISIBLE, len(STATIONS))):
        y = LIST_Y + (i - top) * ROW_H
        if not shown(y, y + ROW_H):
            continue
        name, genre, url, key = STATIONS[i]
        playing = st['playing'] == i
        hov = st['hover'] == i
        empty = url.startswith('local:') and genre.startswith('EMPTY')
        if playing or hov:
            k.path(cr, EDGE - 8, y + .5, ROW_R - EDGE + 8, ROW_H - 1, 4)
            rgba(cr, RED if playing else TXT, .10 if playing else .05)
            cr.fill()
        base = y + 15
        monogram(cr, key, name, EDGE, y + 2, RED if playing else (TXT if hov else DIM),
                 1.0 if playing else (.9 if hov else (.45 if empty else .8)), live=playing)
        if playing:
            gx = LIST_R
            gw = k.text(cr, genre, gx, base - 1, 8, RED, align='right', alpha=.85)
            k.pip(cr, gx - gw - 10, y + ROW_H / 2, 'LIVE', now=t, r=3.5)
            limit = gx - gw - 20 - 8 - 22              # pip, gap, equaliser
        else:
            gw = k.text(cr, genre, LIST_R, base - 1, 8, DIM, align='right', alpha=.5 if empty else .8)
            limit = LIST_R - gw - 12
        col = RED if playing else (DIM if empty else TXT)
        nw = k.text(cr, name, NAME_X, base, 15, col, bold=True, font=FONT,
                    alpha=1.0 if playing or hov else .82, maxw=limit - NAME_X)
        if playing:
            ex = NAME_X + nw + 8
            for b, h in enumerate(eq_heights(t, st.get('level', 0.0))):
                rgba(cr, RED, .9)
                cr.rectangle(ex + b * 4, base - h, 2, h)
                cr.fill()
        elif hov and not url.startswith('local:'):
            # the in-game station it sounds like, only while pointed at and only if it fits
            tag = '~ ' + INGAME[key][1]
            tx = NAME_X + nw + 8
            if tx + _measure(cr, tag, 8, MONO) < limit:
                k.text(cr, tag, tx, base - 1, 8, DIM, alpha=.7)
    cr.restore()

    # slim scrollbar: a 1 px muted track, an accent thumb, a tick where the live row is
    if len(STATIONS) > VISIBLE and shown(LIST_Y, LIST_Y + LIST_H):
        sx, sy, sw_, sh = SBAR
        rgba(cr, DIM, 0.25)
        cr.rectangle(sx + .5, sy, 1, sh)
        cr.fill()
        th = max(16, sh * VISIBLE / len(STATIONS))
        ty = sy + (sh - th) * top / (len(STATIONS) - VISIBLE)
        rgba(cr, RED, 0.95 if st.get('sbar_hover') else 0.6)
        cr.rectangle(sx, ty, sw_, th)
        cr.fill()
        if on:
            py = sy + sh * (st['playing'] + 0.5) / len(STATIONS)
            rgba(cr, RED)
            cr.rectangle(sx - 4, py - 1, 2, 2)
            cr.fill()

    # footer: now playing + volume
    if shown(FOOT_RULE, H):
        FRAME['marquee'] = False
        rgba(cr, DIM, 0.25)
        cr.rectangle(EDGE, FOOT_RULE, W - 2 * EDGE, 1)
        cr.fill()
        if on:
            label = (st['title'] or _THEME.label('TUNING IN…')).upper()
            k.icon(cr, 'play', EDGE + 4, FOOT_Y - 4.5, 9, RED)
            bx, by, bw, bh = TITLE_BOX
            tw = _measure(cr, label, 13, FONT)
            cr.save()
            cr.rectangle(bx, by, bw, bh)
            cr.clip()
            if tw > bw:   # marquee for long titles
                FRAME['marquee'] = True
                span = tw + 40
                off = (t * 30) % span
                k.text(cr, label, bx - off, FOOT_Y, 13, TXT, bold=True, font=FONT)
                k.text(cr, label, bx - off + span, FOOT_Y, 13, TXT, bold=True, font=FONT)
            else:
                k.text(cr, label, bx, FOOT_Y, 13, TXT, bold=True, font=FONT)
            cr.restore()
        else:
            k.text(cr, _THEME.label('SELECT A STATION TO TUNE IN'), EDGE, FOOT_Y, 12, DIM, bold=True,
                   font=FONT, maxw=VOL[0] - 40 - EDGE)
        vx, vy, vw, vh = VOL
        k.label(cr, 'VOL', vx - 8, FOOT_Y - 1, align='right', bold=True)
        k.meter(cr, vx, vy, vw, st['volume'], h=vh)


def station_art(i):
    """240x240 'cover' for MPRIS/the deck: in-game logo + real station name."""
    os.makedirs(ART_DIR, exist_ok=True)
    name, genre, _, key = STATIONS[i]
    slug = ''.join(c if c.isalnum() else '-' for c in name.lower()).strip('-')
    painted = INGAME[key][2] is None    # a numeral dial: a gilt-framed programme card, in the live colours
    if painted:
        slug += '-' + hashlib.sha1(repr((RED, TEAL, INK)).encode()).hexdigest()[:8]
    path = os.path.join(ART_DIR, 'station-%s.png' % slug)
    if os.path.exists(path):
        return path
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, 240, 240)
    cr = cairo.Context(s)
    if painted:
        g = cairo.RadialGradient(120, 84, 10, 120, 84, 190)
        g.add_color_stop_rgb(0, *(INK[i] + (RED[i] - INK[i]) * 0.22 for i in range(3)))
        g.add_color_stop_rgb(1, *INK)
        cr.set_source(g)
        cr.paint()
        rgba(cr, RED, 0.9)
        cr.set_line_width(2)
        cr.rectangle(9, 9, 222, 222)
        cr.stroke()
        cr.set_line_width(1)
        cr.rectangle(15.5, 15.5, 209, 209)
        cr.stroke()
    else:
        g = cairo.LinearGradient(0, 0, 240, 240)
        g.add_color_stop_rgb(0, 0.10, 0.03, 0.07)
        g.add_color_stop_rgb(1, 0.03, 0.04, 0.08)
        cr.set_source(g)
        cr.paint()
        for k in range(0, 240, 6):          # scanlines
            cr.set_source_rgba(1, 1, 1, 0.03)
            cr.rectangle(0, k, 240, 2)
            cr.fill()
        chamfer(cr, 10, 10, 220, 220, 26)
        rgba(cr, RED, 0.9)
        cr.set_line_width(3)
        cr.stroke()
    emblem(cr, key, 34, 28, 172, 108, RED, row=False)
    freq, game, _ = INGAME[key]
    size = 22
    while size > 12:
        face, real = _THEME.face(FONT, size)
        cr.select_font_face(face, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(real)
        if cr.text_extents(name).x_advance <= 196:
            break
        size -= 1
    text(cr, name, 120, 166, size, TXT, bold=True, align='center')
    text(cr, genre, 120, 190, 13, TEAL, align='center', font=MONO)
    text(cr, '~ %s %s' % (freq, game), 120, 210, 10, DIM, align='center', font=MONO)
    s.write_to_png(path)
    return path


# ---------------------------------------------------------------- MPRIS
MPRIS_XML = '''
<node>
  <interface name="org.mpris.MediaPlayer2">
    <method name="Raise"/><method name="Quit"/>
    <property name="CanQuit" type="b" access="read"/>
    <property name="CanRaise" type="b" access="read"/>
    <property name="HasTrackList" type="b" access="read"/>
    <property name="Identity" type="s" access="read"/>
    <property name="SupportedUriSchemes" type="as" access="read"/>
    <property name="SupportedMimeTypes" type="as" access="read"/>
  </interface>
  <interface name="org.mpris.MediaPlayer2.Player">
    <method name="Next"/><method name="Previous"/><method name="Pause"/>
    <method name="PlayPause"/><method name="Stop"/><method name="Play"/>
    <method name="Seek"><arg direction="in" type="x"/></method>
    <method name="SetPosition"><arg direction="in" type="o"/><arg direction="in" type="x"/></method>
    <method name="OpenUri"><arg direction="in" type="s"/></method>
    <signal name="Seeked"><arg type="x"/></signal>
    <property name="PlaybackStatus" type="s" access="read"/>
    <property name="Rate" type="d" access="readwrite"/>
    <property name="Metadata" type="a{sv}" access="read"/>
    <property name="Volume" type="d" access="readwrite"/>
    <property name="Position" type="x" access="read"/>
    <property name="MinimumRate" type="d" access="read"/>
    <property name="MaximumRate" type="d" access="read"/>
    <property name="CanGoNext" type="b" access="read"/>
    <property name="CanGoPrevious" type="b" access="read"/>
    <property name="CanPlay" type="b" access="read"/>
    <property name="CanPause" type="b" access="read"/>
    <property name="CanSeek" type="b" access="read"/>
    <property name="CanControl" type="b" access="read"/>
  </interface>
</node>'''
PATH = '/org/mpris/MediaPlayer2'


class Mpris:
    def __init__(self, radio):
        self.radio = radio
        self.conn = None
        self.node = Gio.DBusNodeInfo.new_for_xml(MPRIS_XML)
        Gio.bus_own_name(Gio.BusType.SESSION, 'org.mpris.MediaPlayer2.nightcity-radio',
                         Gio.BusNameOwnerFlags.NONE, self.on_bus, None, None)

    def on_bus(self, conn, _name):
        self.conn = conn
        for iface in self.node.interfaces:
            conn.register_object(PATH, iface, self.on_call, self.on_get, self.on_set)

    def metadata(self):
        r = self.radio
        if r.playing is None:
            return {'mpris:trackid': GLib.Variant('o', PATH + '/none')}
        name, genre, url, key = STATIONS[r.playing]
        title = r.title or name
        art = r.cover if (r.local and r.cover) else station_art(r.playing)
        artist, _, song = title.partition(' - ')
        md = {
            'mpris:trackid': GLib.Variant('o', PATH + '/station%d' % r.playing),
            'xesam:title': GLib.Variant('s', song or title),
            'xesam:artist': GLib.Variant('as', [artist if song else name]),
            'xesam:album': GLib.Variant('s', '%s  ~ %s' % (name, INGAME[key][1])),
            'xesam:genre': GLib.Variant('as', [genre]),
            'xesam:url': GLib.Variant('s', url),
            'mpris:artUrl': GLib.Variant('s', 'file://' + art),
        }
        return md

    def props(self, iface):
        r = self.radio
        if iface == 'org.mpris.MediaPlayer2':
            return {'CanQuit': GLib.Variant('b', False), 'CanRaise': GLib.Variant('b', False),
                    'HasTrackList': GLib.Variant('b', False),
                    'Identity': GLib.Variant('s', 'Night City Radio'),
                    'SupportedUriSchemes': GLib.Variant('as', []),
                    'SupportedMimeTypes': GLib.Variant('as', [])}
        return {'PlaybackStatus': GLib.Variant('s', 'Playing' if r.playing is not None else 'Stopped'),
                'Rate': GLib.Variant('d', 1.0), 'MinimumRate': GLib.Variant('d', 1.0),
                'MaximumRate': GLib.Variant('d', 1.0),
                'Metadata': GLib.Variant('a{sv}', self.metadata()),
                'Volume': GLib.Variant('d', r.volume), 'Position': GLib.Variant('x', 0),
                'CanGoNext': GLib.Variant('b', True), 'CanGoPrevious': GLib.Variant('b', True),
                'CanPlay': GLib.Variant('b', True), 'CanPause': GLib.Variant('b', True),
                'CanSeek': GLib.Variant('b', False), 'CanControl': GLib.Variant('b', True)}

    def on_get(self, _c, _s, _p, iface, prop):
        return self.props(iface).get(prop)

    def on_set(self, _c, _s, _p, _iface, prop, value):
        if prop == 'Volume':
            self.radio.set_volume(value.unpack())
        return True

    def on_call(self, _c, _s, _p, _iface, method, _params, inv):
        r = self.radio
        if method in ('Play', 'PlayPause') and r.playing is None:
            r.tune(r.last)
        elif method in ('Pause', 'Stop', 'PlayPause'):
            r.stop()
        elif method in ('Next', 'Previous') and r.local and r.playing is not None:
            r.skip(1 if method == 'Next' else -1)          # own music: skip tracks
        elif method == 'Next' and STATIONS:
            r.tune(((r.playing if r.playing is not None else r.last) + 1) % len(STATIONS))
        elif method == 'Previous' and STATIONS:
            r.tune(((r.playing if r.playing is not None else r.last) - 1) % len(STATIONS))
        inv.return_value(None)

    def changed(self):
        if not self.conn:
            return
        p = self.props('org.mpris.MediaPlayer2.Player')
        changed = {k: p[k] for k in ('PlaybackStatus', 'Metadata', 'Volume')}
        self.conn.emit_signal(None, PATH, 'org.freedesktop.DBus.Properties', 'PropertiesChanged',
                              GLib.Variant('(sa{sv}as)', ('org.mpris.MediaPlayer2.Player', changed, [])))


# ---------------------------------------------------------------- app
class Radio(Gtk.Window):
    def __init__(self):
        super().__init__(title='nightcity-radio')
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.set_app_paintable(True)
        self.set_decorated(False)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_below(True)
        self.set_accept_focus(False)
        self.stick()
        from nightcity_layout import Shell
        self.shell = Shell(self, 'radio')         # placement, scale, minimize, right-click menu
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK
                        | Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.connect('draw', self.on_draw)
        self.connect('button-press-event', self.on_click)
        self.connect('button-release-event', self.on_release)
        self.connect('motion-notify-event', self.on_motion)
        self.connect('leave-notify-event', self.on_leave)
        self.connect('scroll-event', self.on_scroll)
        self.connect('destroy', Gtk.main_quit)

        self.playing = None
        self.title = ''
        self.status = ''
        self.hover = None
        self.btn_hover = False
        self.sbar_hover = False
        self.dragging = False
        self.scroll = 0
        self.scroll_acc = 0.0
        self.t0 = time.time()
        st = self.load()
        self.mode = st.get('mode', 'ALL') if st.get('mode') in MODES else 'ALL'
        self.vibe = _THEME.vibe
        self.lasts = st.get('lasts') if isinstance(st.get('lasts'), dict) else {}   # last station of each dial
        set_dial(self.vibe)
        rebuild_stations(self.mode)
        self.local = None          # {'key', 'tracks', 'pos'} while a local station plays
        self.cover = None
        self.mode_hover = False
        self.last = self.restore_last(st)
        if self.lasts.get(self.vibe) in URLS:
            self.last = URLS.index(self.lasts[self.vibe])
        try:
            self.volume = max(0.0, min(1.0, float(st.get('volume', 0.6))))
        except (TypeError, ValueError):
            self.volume = 0.6
        self.reveal(self.last, center=True)     # keep the last/playing row in view

        self.player = Gst.ElementFactory.make('playbin', 'radio')
        self.player.set_property('flags', PLAY_FLAGS)            # audio only
        self.player.connect('source-setup', self.on_source_setup)
        self.player.set_property('volume', self.volume ** 2)   # perceptual curve
        bus = self.player.get_bus()
        bus.add_signal_watch()
        bus.connect('message', self.on_message)
        self.retry_id = 0
        self.retries = 0           # failed reconnects in a row (backs off the retry delay)
        self.watch_id = 0          # tuning watchdog: a stream that never starts counts as lost
        self.buffering = False     # paused by us while the network buffer refills
        self.save_id = 0           # debounced state write (volume wheel)

        self.mpris = Mpris(self)
        self.beat = None           # 12 fps frame clock, only while something plays
        from nightcity_kit import Audio
        self.audio = getattr(self.shell, 'audio', None) or Audio()   # the cava level the Shell already reads
        GLib.timeout_add_seconds(1, self.tick)
        GLib.timeout_add_seconds(45, self.rescan)

    # state
    def load(self):
        try:
            return json.load(open(STATE))
        except (OSError, ValueError):
            return {}

    @staticmethod
    def restore_last(st):
        """Station index from the state file: by stream URL (v2), or the v1 index."""
        url = st.get('station')
        if url in URLS:
            return URLS.index(url)
        old = st.get('last')
        if isinstance(old, int) and 0 <= old < len(LEGACY_URLS) and LEGACY_URLS[old] in URLS:
            return URLS.index(LEGACY_URLS[old])
        if LEGACY_URLS[0] in URLS:
            return URLS.index(LEGACY_URLS[0])   # Nightride FM
        return 0

    def save(self):
        if self.save_id:
            GLib.source_remove(self.save_id)
            self.save_id = 0
        cur = URLS[self.last] if 0 <= self.last < len(URLS) else None
        if cur and not (GUEST and cur == GUEST[0][2]):
            self.lasts[self.vibe] = cur
        # atomic write: a crash or a full disk never leaves a truncated radio.json behind
        tmp = STATE + '.tmp'
        try:
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            with open(tmp, 'w') as f:
                json.dump({'station': cur, 'volume': round(self.volume, 3), 'mode': self.mode,
                           'lasts': self.lasts}, f)
            os.replace(tmp, STATE)
        except OSError as e:
            print('radio: cannot save state: %s' % e, file=sys.stderr)

    def save_later(self):
        """Coalesce bursts (smooth-scroll volume) into one write."""
        if not self.save_id:
            self.save_id = GLib.timeout_add(800, self._save_due)

    def _save_due(self):
        self.save_id = 0
        self.save()
        return False

    def sync_vibe(self):
        """The preset changed its vibe: bring in that dial. An online stream that is playing
        keeps playing and keeps a row at the top until another station is tuned."""
        vibe = _THEME.vibe
        if vibe == self.vibe:
            return
        guest = None
        if self.local:
            self.stop()                 # the offline library belongs to the dial we are leaving
        elif self.playing is not None:
            guest = STATIONS[self.playing]
        self.vibe = vibe
        set_dial(vibe, guest)
        rebuild_stations(self.mode)
        self.playing = URLS.index(guest[2]) if guest and guest[2] in URLS else None
        if self.playing is not None:
            self.last = self.playing
        else:
            self.last = URLS.index(self.lasts[vibe]) if self.lasts.get(vibe) in URLS else 0
        self.scroll = 0
        self.reveal(self.last, center=True)
        self.mpris.changed()
        self.queue_draw()

    # source mode / library
    def current_url(self):
        return URLS[self.playing] if self.playing is not None and self.playing < len(URLS) else None

    def apply_stations(self, keep_url):
        """Rebuild the list and keep the playing station (by URL) if it still exists."""
        last_url = URLS[self.last] if 0 <= self.last < len(URLS) else None
        rebuild_stations(self.mode)
        if keep_url in URLS:
            self.playing = URLS.index(keep_url)
        elif keep_url is not None:
            self.stop()                 # e.g. switched to LOCAL while an online station played
        self.last = URLS.index(last_url) if last_url in URLS else (self.playing or 0)
        self.set_scroll(self.scroll)
        self.queue_draw()

    def cycle_mode(self):
        self.mode = MODES[(MODES.index(self.mode) + 1) % len(MODES)]
        self.apply_stations(self.current_url())
        self.save()
        self.mpris.changed()

    def rescan(self):
        if self.mode in ('ALL', 'LOCAL'):
            self.apply_stations(self.current_url())
        return True

    # list scrolling
    def max_scroll(self):
        return max(0, len(STATIONS) - VISIBLE)

    def set_scroll(self, v):
        v = max(0, min(self.max_scroll(), int(v)))
        if v != self.scroll:
            self.scroll = v
            self.queue_draw()

    def reveal(self, i, center=False):
        if center:
            self.set_scroll(i - VISIBLE // 2)
        elif i < self.scroll:
            self.set_scroll(i)
        elif i >= self.scroll + VISIBLE:
            self.set_scroll(i - VISIBLE + 1)

    # playback
    def on_source_setup(self, _playbin, src):
        # never accept a bad TLS certificate on the stream connection
        if src.find_property('ssl-strict') is not None:
            src.set_property('ssl-strict', True)

    def cancel_timers(self):
        """Drop a pending reconnect / tuning watchdog (they belong to the previous tune)."""
        for attr in ('retry_id', 'watch_id'):
            if getattr(self, attr):
                GLib.source_remove(getattr(self, attr))
                setattr(self, attr, 0)
        self.buffering = False

    def tune(self, i, retry=False):
        if not STATIONS:
            return
        i = max(0, min(i, len(STATIONS) - 1))
        uri = STATIONS[i][2]
        self.cancel_timers()
        if not retry:
            self.retries = 0
        if GUEST and uri != GUEST[0][2]:            # the guest from the last dial gives up its row
            set_dial(self.vibe)
            rebuild_stations(self.mode)
            i = URLS.index(uri)
            self.set_scroll(self.scroll)
        if uri.startswith('local:'):
            self.tune_local(i, uri[6:])
            return
        self.local = None
        self.cover = None
        if not safe_uri(uri):                       # https only, refuse anything else
            self.stop()
            self.status = 'REFUSED · NON-HTTPS STREAM'
            self.queue_draw()
            return
        self.player.set_state(Gst.State.NULL)
        self.playing = self.last = i
        self.title = ''
        self.status = 'TUNING %s  ~ %s' % (STATIONS[i][0], INGAME[STATIONS[i][3]][1])
        self.player.set_property('uri', uri)
        self.player.set_state(Gst.State.PLAYING)
        self.watch_id = GLib.timeout_add_seconds(TUNE_TIMEOUT, self.tune_timeout, uri)
        self.reveal(i)
        if not retry:
            self.save()
        self.start_anim()
        self.mpris.changed()
        self.queue_draw()

    # ---- local stations: shuffled "broadcast" of the folder's files
    def tune_local(self, i, key):
        tracks = scan_local(key)
        if not tracks:
            self.stop()
            self.status = 'NO MUSIC YET · ~/Music/%s/%s' % (os.path.basename(LOCAL_ROOT), LOCAL_DIRS[key])
            self.queue_draw()
            return
        day = time.strftime('%Y%m%d')
        order = list(tracks)
        random.Random(day + key).shuffle(order)        # same running order all day, like a playlist log
        pos = int(time.time() // 240) % len(order)      # where the "broadcast" is right now
        self.player.set_state(Gst.State.NULL)
        self.playing = self.last = i
        self.local = {'key': key, 'tracks': order, 'pos': pos, 'seek': True, 'fails': 0}
        self.status = 'TUNING %s  ·  OFFLINE' % STATIONS[i][0]
        self.reveal(i)
        self.save()
        self.start_anim()
        self.play_local()

    def play_local(self):
        loc = self.local
        path = loc['tracks'][loc['pos'] % len(loc['tracks'])]
        uri = Gst.filename_to_uri(path)
        if not safe_uri(uri):                           # must stay inside the library
            loc['fails'] += 1
            if loc['fails'] >= len(loc['tracks']):      # nothing playable: don't recurse forever
                self.stop()
                self.status = 'NO PLAYABLE FILES IN THIS STATION'
                return
            self.skip(1)
            return
        self.title = os.path.splitext(os.path.basename(path))[0]
        self.cover = None
        self.player.set_state(Gst.State.NULL)
        self.player.set_property('uri', uri)
        self.player.set_state(Gst.State.PLAYING)
        self.mpris.changed()
        self.queue_draw()

    def skip(self, step):
        if not self.local:
            return
        self.local['pos'] = (self.local['pos'] + step) % len(self.local['tracks'])
        self.local['seek'] = False
        self.play_local()

    def mid_broadcast_seek(self):
        """First song after tuning in starts part-way through, like joining a live show."""
        if not (self.local and self.local.get('seek')):
            return False
        self.local['seek'] = False
        ok, dur = self.player.query_duration(Gst.Format.TIME)
        if ok and dur > 60 * Gst.SECOND:
            frac = random.uniform(0.1, 0.5)
            self.player.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, int(dur * frac))
        return False

    def save_cover(self, taglist):
        ok, sample = taglist.get_sample('image')
        if not ok:
            ok, sample = taglist.get_sample('preview-image')
        if not ok:
            return
        buf = sample.get_buffer()
        ok, info = buf.map(Gst.MapFlags.READ)
        if not ok:
            return
        try:
            data = bytes(info.data)
        finally:
            buf.unmap(info)
        if 0 < len(data) <= 8 * 1024 * 1024:
            os.makedirs(ART_DIR, exist_ok=True)
            path = os.path.join(ART_DIR, 'local-cover-%s.img' % hashlib.sha1(data).hexdigest()[:16])
            if not os.path.exists(path):
                with open(path, 'wb') as f:
                    f.write(data)
            self.cover = path

    def stop(self):
        self.player.set_state(Gst.State.NULL)
        self.local = None
        self.cover = None
        self.playing = None
        self.title = ''
        self.status = ''
        self.cancel_timers()
        self.retries = 0
        self.mpris.changed()
        self.queue_draw()

    def set_volume(self, v):
        self.volume = max(0.0, min(1.0, v))
        self.player.set_property('volume', self.volume ** 2)
        self.save_later()
        self.mpris.changed()
        self.queue_draw()

    def on_message(self, _bus, m):
        if m.type == Gst.MessageType.TAG:
            tl = m.parse_tag()
            ok, v = tl.get_string('title')
            v = clean_title(v) if ok and v else ''
            if self.local:
                ok_a, artist = tl.get_string('artist')
                if ok_a and artist and v:
                    v = clean_title(artist + ' - ' + v)
                cover = self.cover
                self.save_cover(tl)
                if self.cover != cover and not (v and v != self.title):
                    self.mpris.changed()                   # new album art for the deck
            if v and v != self.title:
                self.title = v
                self.status = ''
                self.mpris.changed()
                self.queue_draw()
        elif m.type == Gst.MessageType.STATE_CHANGED and m.src == self.player:
            if m.parse_state_changed()[1] == Gst.State.PLAYING:
                if self.status.startswith(('TUNING', 'BUFFERING')):
                    self.status = ''
                    self.queue_draw()
                if self.watch_id:                          # it started: the watchdog can stand down
                    GLib.source_remove(self.watch_id)
                    self.watch_id = 0
                if not self.local:
                    self.retries = 0
                if self.local and self.local.get('seek'):
                    GLib.timeout_add(300, self.mid_broadcast_seek)
        elif m.type == Gst.MessageType.BUFFERING and self.playing is not None and not self.local:
            # network stream: hold playback while the buffer refills instead of stuttering through it
            pct = m.parse_buffering()
            if pct < 100 and not self.buffering:
                self.buffering = True
                self.player.set_state(Gst.State.PAUSED)
            elif pct >= 100 and self.buffering:
                self.buffering = False
                self.player.set_state(Gst.State.PLAYING)
            if pct < 100 and not self.status.startswith('SIGNAL'):
                self.status = 'BUFFERING %d%%' % pct
                self.queue_draw()
        elif m.type == Gst.MessageType.EOS and self.local:
            self.local['fails'] = 0
            self.skip(1)                                   # next track in the broadcast
        elif m.type == Gst.MessageType.ERROR and self.local:
            self.local['fails'] += 1                       # unreadable file: move on
            if self.local['fails'] < len(self.local['tracks']):
                self.skip(1)
            else:
                self.stop()
                self.status = 'NO PLAYABLE FILES IN THIS STATION'
                self.queue_draw()
        elif m.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS) and self.playing is not None:
            # stream dropped (error) or the server closed it (EOS): show it and reconnect
            if m.type == Gst.MessageType.ERROR:
                err, _dbg = m.parse_error()
                print('radio: stream error on %s: %s' % (self.current_url(), err.message), file=sys.stderr)
            self.signal_lost()

    def signal_lost(self):
        self.status = 'SIGNAL LOST · RETRYING'
        self.player.set_state(Gst.State.NULL)
        self.buffering = False
        if self.watch_id:
            GLib.source_remove(self.watch_id)
            self.watch_id = 0
        if not self.retry_id:
            delay = RETRY_DELAYS[min(self.retries, len(RETRY_DELAYS) - 1)]
            self.retries += 1
            self.retry_id = GLib.timeout_add_seconds(delay, self.retry, self.current_url())
        self.queue_draw()

    def tune_timeout(self, uri):
        """The stream connected (or not) but never started playing."""
        self.watch_id = 0
        if self.current_url() == uri and not self.local:
            print('radio: %s did not start within %ds' % (uri, TUNE_TIMEOUT), file=sys.stderr)
            self.signal_lost()
        return False

    def retry(self, uri):
        # by URL, not by row: the list may have been rebuilt (rescan, mode, dial) meanwhile
        self.retry_id = 0
        if uri and self.current_url() == uri:
            self.tune(URLS.index(uri), retry=True)
        return False

    # animation: 12 fps on the shared frame grid while playing, nothing at all when idle.
    # Each frame redraws only the live row (equaliser, LIVE pip) and, for a long title, the marquee.
    def start_anim(self):
        if self.beat is None:
            from nightcity_layout import Beat
            self.beat = Beat(12, self.anim)

    def anim(self):
        if self.playing is None:
            self.beat = None
            return False
        if not self.shell.active:
            return True                          # covered or minimized: keep the clock, draw nothing
        row = self.playing - self.scroll
        if 0 <= row < VISIBLE:
            self.shell.queue_area(EDGE - 8, LIST_Y + row * ROW_H, ROW_R - EDGE + 8, ROW_H)
        if FRAME['marquee']:
            self.shell.queue_area(*TITLE_BOX)
        return True

    def tick(self):
        self.sync_vibe()                         # theme changes redraw on their own (Theme.poll)
        return True

    def state(self):
        return {'playing': self.playing, 'hover': self.hover, 'title': self.title,
                'volume': self.volume, 't': time.time() - self.t0, 'status': self.status,
                'btn_hover': self.btn_hover, 'scroll': self.scroll,
                'mode': self.mode, 'mode_hover': self.mode_hover,
                'sbar_hover': self.sbar_hover or self.dragging,
                'level': self.audio.read() if self.playing is not None else 0.0}

    def on_draw(self, _w, cr):
        draw(cr, self.state())
        return False

    # input
    def row_at(self, x, y):
        if EDGE - 8 <= x <= ROW_R and LIST_Y <= y < LIST_Y + LIST_H:
            i = self.scroll + int((y - LIST_Y) // ROW_H)
            return i if i < len(STATIONS) else None
        return None

    def in_list(self, x, y):
        return 0 <= x <= W and LIST_Y - 4 <= y < LIST_Y + LIST_H

    def in_sbar(self, x, y):
        return (len(STATIONS) > VISIBLE and ROW_R < x <= W - 6
                and LIST_Y <= y < LIST_Y + LIST_H)

    def drag_to(self, y):
        sy, sh = SBAR[1], SBAR[3]
        self.set_scroll(round((y - sy) / sh * len(STATIONS) - VISIBLE / 2))

    def in_rect(self, r, x, y, pad=0):
        return r[0] - pad <= x <= r[0] + r[2] + pad and r[1] - pad <= y <= r[1] + r[3] + pad

    def on_click(self, _w, ev):
        if ev.button != 1 or ev.type != Gdk.EventType.BUTTON_PRESS:
            return True
        if self.in_rect(MODE_BTN, ev.x, ev.y):
            self.cycle_mode()
            return True
        if self.in_rect(BTN, ev.x, ev.y):
            if self.playing is None:
                self.tune(self.last)
            else:
                self.stop()
            return True
        if self.in_rect(VOL, ev.x, ev.y, pad=8):
            self.set_volume((ev.x - VOL[0]) / VOL[2])
            return True
        if self.in_sbar(ev.x, ev.y):
            self.dragging = True
            self.drag_to(ev.y)
            self.queue_draw()
            return True
        i = self.row_at(ev.x, ev.y)
        if i is not None:
            if self.playing == i:
                self.stop()
            else:
                self.tune(i)
        return True

    def on_release(self, _w, ev):
        if self.dragging:
            self.dragging = False
            self.queue_draw()
        return True

    def on_scroll(self, _w, ev):
        if self.in_list(ev.x, ev.y) and len(STATIONS) > VISIBLE:
            # wheel over the list scrolls it, one row per notch
            if ev.direction == Gdk.ScrollDirection.UP:
                self.set_scroll(self.scroll - 1)
            elif ev.direction == Gdk.ScrollDirection.DOWN:
                self.set_scroll(self.scroll + 1)
            elif ev.direction == Gdk.ScrollDirection.SMOOTH:
                self.scroll_acc += ev.delta_y
                steps = int(self.scroll_acc)
                if steps:
                    self.scroll_acc -= steps
                    self.set_scroll(self.scroll + steps)
            self.on_motion(_w, ev)          # hovered row moved under the pointer
            return True
        step = 0.05
        if ev.direction == Gdk.ScrollDirection.UP:
            self.set_volume(self.volume + step)
        elif ev.direction == Gdk.ScrollDirection.DOWN:
            self.set_volume(self.volume - step)
        elif ev.direction == Gdk.ScrollDirection.SMOOTH:
            self.set_volume(self.volume - ev.delta_y * step)
        return True

    def on_motion(self, _w, ev):
        if self.dragging:
            self.drag_to(ev.y)
            return True
        hov = self.row_at(ev.x, ev.y)
        bh = self.in_rect(BTN, ev.x, ev.y)
        sb = self.in_sbar(ev.x, ev.y)
        mh = self.in_rect(MODE_BTN, ev.x, ev.y)
        if hov != self.hover or bh != self.btn_hover or sb != self.sbar_hover or mh != self.mode_hover:
            self.hover, self.btn_hover, self.sbar_hover, self.mode_hover = hov, bh, sb, mh
            win = self.get_window()
            clickable = hov is not None or bh or sb or mh or self.in_rect(VOL, ev.x, ev.y, 8)
            if win:
                win.set_cursor(Gdk.Cursor.new_from_name(win.get_display(), 'pointer') if clickable else None)
            self.queue_draw()
        return True

    def on_leave(self, *_):
        if self.dragging:
            return
        self.hover, self.btn_hover, self.sbar_hover, self.mode_hover = None, False, False, False
        self.queue_draw()


def main():
    Gst.init(None)
    if len(sys.argv) > 2 and sys.argv[1] == '--render':
        mode = sys.argv[sys.argv.index('--mode') + 1] if '--mode' in sys.argv else 'ALL'
        set_dial(_THEME.vibe)
        rebuild_stations(mode)
        play = int(sys.argv[sys.argv.index('--play') + 1]) if '--play' in sys.argv else None
        top = 0 if play is None else max(0, min(len(STATIONS) - VISIBLE, play - VISIBLE // 2))
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
        ctx = cairo.Context(s)
        fo = cairo.FontOptions()
        fo.set_antialias(cairo.ANTIALIAS_GRAY)      # subpixel AA smears coloured text on a transparent PNG
        ctx.set_font_options(fo)
        hover = int(sys.argv[sys.argv.index('--hover') + 1]) if '--hover' in sys.argv else None
        draw(ctx, {'playing': play, 'hover': hover, 'btn_hover': False,
                                'title': 'Thy Behest - Savage' if play is not None else '',
                                'volume': 0.6, 't': 1.3, 'status': '', 'scroll': top, 'mode': mode,
                                'level': float(sys.argv[sys.argv.index('--level') + 1]) if '--level' in sys.argv else 0.0})
        s.write_to_png(sys.argv[2])
        return
    Radio().show_all()
    Gtk.main()



# Shared styling; widgets retain their behavior and reload tokens live.
sys.path.insert(0, os.path.expanduser('~/.local/share/nightcity-theme'))
from nightcity_theme import Theme
_THEME = Theme(globals())
from nightcity_kit import kit
k = kit(globals())             # the shared controls, painted with the live roles above

if __name__ == '__main__':
    main()

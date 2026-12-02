#!/usr/bin/env bash
# Night City desktop widgets — installer. Installs for the current user only (no root needed,
# except for --deps). Run it again to update; your settings and your own themes are kept.
#
#   ./install.sh                  install / update and start the widgets
#   ./install.sh --deps           also install the system packages (apt; asks for sudo)
#   ./install.sh --with-dock      also run the "Neon Tabs" dock (replaces Plank-style docks)
#   ./install.sh --with-ghostty   also recolour the Ghostty terminal on every theme switch
#   ./install.sh --with-led       also drive MSI Mystic Light RGB (needs the udev rule, see docs)
#   ./install.sh --fetch          download every theme's wallpapers now (~150 MB) instead of on first use
#   ./install.sh --no-start       install only, do not (re)start anything
#   ./install.sh --no-systemd     copy files only (no systemd at all; for testing)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPS=0 DOCK=0 GHOSTTY=0 LED=0 FETCH=0 START=1 SYSTEMD=1
for a in "$@"; do
  case "$a" in
    --deps) DEPS=1 ;; --with-dock) DOCK=1 ;; --with-ghostty) GHOSTTY=1 ;; --with-led) LED=1 ;;
    --fetch) FETCH=1 ;; --no-start) START=0 ;; --no-systemd) SYSTEMD=0; START=0 ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) echo "unknown option: $a (see --help)" >&2; exit 2 ;;
  esac
done

say()  { printf '\033[1;36m::\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*" >&2; }

SHARE="$HOME/.local/share"
CONF="$HOME/.config"
UNITS="$CONF/systemd/user"

# ---- system packages
if [ "$DEPS" = 1 ]; then
  if command -v apt-get >/dev/null; then
    say "Installing system packages (sudo)"
    sudo apt-get install -y python3 python3-gi python3-gi-cairo python3-cairo python3-numpy python3-pil \
      gir1.2-gtk-3.0 gir1.2-wnck-3.0 gir1.2-gstreamer-1.0 gstreamer1.0-plugins-good gstreamer1.0-plugins-bad \
      gstreamer1.0-libav conky-all cava x11-xserver-utils pulseaudio-utils playerctl curl fontconfig rsync
  else
    warn "--deps knows apt only. Install the equivalents of: python3-gi, python3-cairo, numpy, pillow, GTK 3,"
    warn "Wnck 3, GStreamer (good/bad/libav), conky, cava, xrandr, pactl, playerctl, curl, rsync."
  fi
fi

# ---- sanity
command -v python3 >/dev/null || { warn "python3 is required"; exit 1; }
command -v rsync >/dev/null || { warn "rsync is required (sudo apt install rsync)"; exit 1; }
python3 -c 'import gi, cairo, numpy, PIL' 2>/dev/null || warn "Python modules missing: run ./install.sh --deps (or see README)"
[ "${XDG_SESSION_TYPE:-x11}" = x11 ] || warn "This is not an X11 session: the widgets need X11 (Wayland is not supported)."
case "${XDG_CURRENT_DESKTOP:-}" in *Cinnamon*|*X-Cinnamon*|"") ;; *) warn "Not Cinnamon (${XDG_CURRENT_DESKTOP}): the widgets and themes work; the wallpaper and the rest of the desktop are not themed (see README)." ;; esac

# ---- code
mkdir -p "$SHARE"
say "Installing the widgets into $SHARE"
for d in "$HERE"/share/nightcity-*; do
  # --delete keeps the code exact; wallpapers/ and icons/ are left alone (older installs keep images there)
  rsync -a --delete --exclude=__pycache__ --exclude=wallpapers/ --exclude=icons/ "$d/" "$SHARE/$(basename "$d")/"
done
mkdir -p "$SHARE/cinnamon/extensions"
for d in "$HERE"/share/cinnamon-extensions/*; do
  rsync -a --delete "$d/" "$SHARE/cinnamon/extensions/$(basename "$d")/"
done
mkdir -p "$HOME/.local/bin"
install -m 755 "$HERE/bin/nightcity" "$HOME/.local/bin/nightcity"

# ---- fonts (all under the SIL Open Font License, see fonts/OFL.txt)
say "Installing fonts"
mkdir -p "$SHARE/fonts/nightcity"
cp -f "$HERE"/fonts/*.ttf "$SHARE/fonts/nightcity/"
fc-cache -f "$SHARE/fonts/nightcity" >/dev/null 2>&1 || true

# ---- configs (an existing, different HUD config is kept aside, never lost)
say "Installing the HUD (conky) and visualiser (cava) configs"
if [ -d "$CONF/conky/cyberpunk" ] && ! diff -rq "$HERE/config/conky/cyberpunk" "$CONF/conky/cyberpunk" >/dev/null 2>&1; then
  keep="$CONF/conky/cyberpunk.before-nightcity-$(date +%Y%m%d%H%M%S)"
  cp -a "$CONF/conky/cyberpunk" "$keep"
  say "  your previous HUD config is kept in $keep"
fi
mkdir -p "$CONF/conky" "$CONF/cava"
rsync -a --exclude=__pycache__ "$HERE/config/conky/cyberpunk/" "$CONF/conky/cyberpunk/"
chmod +x "$CONF/conky/cyberpunk/scripts/"* "$CONF/conky/cyberpunk/start.sh" 2>/dev/null || true
cp -f "$HERE/config/cava/conky.conf" "$CONF/cava/conky.conf"

# ---- settings and themes: added, never overwritten
mkdir -p "$CONF/nightcity/themes" "$HOME/.cache/nightcity/wallpapers"
added=0
for t in "$HERE"/themes/*.json; do
  dest="$CONF/nightcity/themes/$(basename "$t")"
  if [ ! -e "$dest" ]; then cp "$t" "$dest"; added=$((added + 1)); fi
done
say "Themes: $added added to $CONF/nightcity/themes (existing ones left as they are)"

# ---- desktop entries
mkdir -p "$SHARE/applications" "$CONF/autostart"
cp -f "$HERE"/applications/*.desktop "$SHARE/applications/"
cp -f "$HERE/autostart/nightcity.desktop" "$CONF/autostart/nightcity.desktop"

# ---- services
if [ "$SYSTEMD" = 1 ]; then
  say "Installing the services into $UNITS"
  mkdir -p "$UNITS"
  for f in "$HERE"/systemd/*; do
    name="$(basename "$f")"
    case "$name" in
      nightcity-led.*) [ "$LED" = 1 ] || continue ;;
      nightcity-ghostty.*) [ "$GHOSTTY" = 1 ] || continue ;;
      nightcity-dock.*) [ "$DOCK" = 1 ] || continue ;;
    esac
    if [ -d "$f" ]; then rsync -a --delete "$f/" "$UNITS/$name/"; else cp -f "$f" "$UNITS/$name"; fi
  done
  if [ "$DOCK" = 0 ]; then
    sed -i 's/ nightcity-dock.service//' "$UNITS/nightcity.target"
  fi
  systemctl --user daemon-reload
  [ "$GHOSTTY" = 1 ] && systemctl --user enable --now nightcity-ghostty.path >/dev/null 2>&1 || true
  [ "$LED" = 1 ] && systemctl --user enable --now nightcity-led.service >/dev/null 2>&1 || true
fi

# ---- first theme, wallpapers
if [ ! -e "$CONF/nightcity/theme.json" ] && [ -n "${DISPLAY:-}" ] && [ "$SYSTEMD" = 1 ]; then
  say "Applying the Cyberpunk theme (downloads its two wallpapers)"
  "$HOME/.local/bin/nightcity" theme apply cyberpunk || \
    { warn "Could not fetch the wallpapers; applying without them"; "$HOME/.local/bin/nightcity" theme apply cyberpunk --no-wallpaper || true; }
fi
if [ "$FETCH" = 1 ]; then
  say "Downloading every theme's wallpapers"
  "$HOME/.local/bin/nightcity" wallpapers fetch || warn "Some wallpapers could not be downloaded (see above)"
fi

if [ "$START" = 1 ] && [ -n "${DISPLAY:-}" ]; then
  say "Starting the widgets"
  "$HOME/.local/bin/nightcity" start
fi

case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) warn "Add ~/.local/bin to your PATH to use the nightcity command." ;; esac
say "Done. Try: nightcity theme studio   ·   nightcity doctor   ·   right-click any widget"

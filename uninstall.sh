#!/usr/bin/env bash
# Night City desktop widgets — uninstaller. Removes the code, services, fonts and launchers.
# Your settings and themes in ~/.config/nightcity stay unless you pass --purge.
set -euo pipefail
PURGE=0
[ "${1:-}" = --purge ] && PURGE=1

SHARE="$HOME/.local/share"
CONF="$HOME/.config"
UNITS="$CONF/systemd/user"

systemctl --user stop nightcity.target 'nightcity-*' 2>/dev/null || true
systemctl --user disable nightcity-ghostty.path nightcity-led.service 2>/dev/null || true
rm -rf "$UNITS"/nightcity* "$SHARE"/nightcity-* "$SHARE/cinnamon/extensions/"nightcity-* "$SHARE/fonts/nightcity"
rm -f "$HOME/.local/bin/nightcity" "$CONF/autostart/nightcity.desktop" "$SHARE/applications/"nightcity-*.desktop
systemctl --user daemon-reload 2>/dev/null || true
fc-cache -f >/dev/null 2>&1 || true
echo "The HUD config in ~/.config/conky/cyberpunk was left in place; delete it if you do not use it."
if [ "$PURGE" = 1 ]; then
  rm -rf "$CONF/nightcity" "$HOME/.cache/nightcity"
  echo "Removed your Night City settings, themes and caches."
else
  echo "Kept your settings and themes in ~/.config/nightcity (run with --purge to remove them)."
fi

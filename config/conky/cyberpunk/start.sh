#!/bin/bash
# Restarts the Night City widgets (they run as systemd user services, see ~/.config/systemd/user/nightcity*)
systemctl --user import-environment DISPLAY XAUTHORITY DBUS_SESSION_BUS_ADDRESS
systemctl --user restart nightcity.target

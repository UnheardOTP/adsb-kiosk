#!/bin/bash
# adsb-kiosk installer for Raspberry Pi OS / Debian.
#
#   sudo ./install.sh                 server + full-screen kiosk display on this machine
#   sudo ./install.sh --server-only   just the server (view it from another screen or PC)
#
# Re-run it any time to update: it copies the new code and restarts, keeping your settings.
#
# Options:
#   --server-only      don't set up the browser/display
#   --port N           server port (default 8080)
#   --import-config    replace the saved settings with ./data/config.json from this folder
#
# The display uses cog (WPE WebKit) drawing straight to the screen: no desktop, no X, no Chromium.
set -euo pipefail

PORT=8080
DISPLAY_SETUP=1
IMPORT=0
while [ $# -gt 0 ]; do
  case "$1" in
    --server-only)   DISPLAY_SETUP=0 ;;
    --port)          PORT="$2"; shift ;;
    --import-config) IMPORT=1 ;;
    -h|--help)       sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)"; exit 1 ;;
  esac
  shift
done

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo $0 $*"; exit 1; }

SRC="$(cd "$(dirname "$0")" && pwd)"
APP=/opt/adsb-kiosk
DATA=/var/lib/adsb-kiosk
SVC_USER=adsbkiosk
[ -f "$SRC/app/server.py" ] || { echo "Run this from the adsb-kiosk folder (app/server.py not found)."; exit 1; }

say() { printf '\n\033[1;33m== %s\033[0m\n' "$*"; }

say "Installing packages"
apt-get update -qq
PKGS="python3 curl"
[ "$DISPLAY_SETUP" = 1 ] && PKGS="$PKGS cog libgles2"
# shellcheck disable=SC2086
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $PKGS
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' \
  || { echo "Python 3.9 or newer is required."; exit 1; }

say "Copying the app to $APP"
id "$SVC_USER" >/dev/null 2>&1 || useradd --system --no-create-home --home-dir "$DATA" --shell /usr/sbin/nologin "$SVC_USER"
mkdir -p "$APP" "$DATA"
rm -rf "$APP/app.new"
cp -r "$SRC/app" "$APP/app.new"
find "$APP/app.new" -name '__pycache__' -prune -exec rm -rf {} +
rm -rf "$APP/app.old"; [ -d "$APP/app" ] && mv "$APP/app" "$APP/app.old"
mv "$APP/app.new" "$APP/app"
chown -R root:root "$APP"

# Bring settings and the airport database across from a Docker/dev copy, if there is one.
if [ -f "$SRC/data/config.json" ]; then
  if [ ! -f "$DATA/config.json" ] || [ "$IMPORT" = 1 ]; then
    [ -f "$DATA/config.json" ] && cp "$DATA/config.json" "$DATA/config.json.bak"
    cp "$SRC/data/config.json" "$DATA/config.json"
    echo "Imported settings from $SRC/data/config.json"
  else
    echo "Keeping existing settings in $DATA (use --import-config to replace them)"
  fi
fi
if [ -f "$SRC/data/coverage.json" ] && [ ! -f "$DATA/coverage.json" ]; then
  cp "$SRC/data/coverage.json" "$DATA/coverage.json"
fi
if [ -d "$SRC/data/ourairports" ] && [ ! -d "$DATA/ourairports" ]; then
  cp -r "$SRC/data/ourairports" "$DATA/ourairports"
fi
chown -R "$SVC_USER:$SVC_USER" "$DATA"

say "Setting up the server service (port $PORT)"
cat > /etc/systemd/system/adsb-kiosk-server.service <<EOF
[Unit]
Description=adsb-kiosk server (map, settings page, data)
After=network-online.target
Wants=network-online.target

[Service]
User=$SVC_USER
Group=$SVC_USER
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=DATA_DIR=$DATA
Environment=PORT=$PORT
WorkingDirectory=$APP/app
ExecStart=/usr/bin/python3 $APP/app/server.py
Restart=always
RestartSec=5
# Hardening: the server only needs its own data folder and the network.
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ReadWritePaths=$DATA
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable adsb-kiosk-server >/dev/null
systemctl restart adsb-kiosk-server

printf 'Waiting for the server'
for _ in $(seq 1 30); do
  curl -sf "http://127.0.0.1:$PORT/api/config" >/dev/null && { echo " ok"; break; }
  printf '.'; sleep 1
done
curl -sf "http://127.0.0.1:$PORT/api/config" >/dev/null \
  || { echo; echo "Server didn't start. See: journalctl -u adsb-kiosk-server -n 50"; exit 1; }

if [ "$DISPLAY_SETUP" = 1 ]; then
  say "Setting up the full-screen display (cog)"
  # Keep a copy of any kiosk this replaces, so it can be put back.
  for f in /usr/local/bin/adsb-kiosk.sh /etc/systemd/system/adsb-kiosk.service; do
    if [ -f "$f" ] && ! grep -q 'adsb-kiosk installer' "$f" && [ ! -f "$f.pre-adsb-kiosk" ]; then
      cp "$f" "$f.pre-adsb-kiosk"; echo "Backed up $f to $f.pre-adsb-kiosk"
    fi
  done
  systemctl stop adsb-kiosk 2>/dev/null || true
  rm -f /usr/local/bin/adsb-kiosk.sh        # the old X/Chromium launcher; cog needs none

  cat > /etc/systemd/system/adsb-kiosk.service <<EOF
# adsb-kiosk installer
[Unit]
Description=adsb-kiosk full-screen display (cog, straight to the screen)
After=adsb-kiosk-server.service network-online.target
Wants=adsb-kiosk-server.service network-online.target
Conflicts=getty@tty1.service

[Service]
Environment=HOME=/root
Environment=TZ=$(cat /etc/timezone 2>/dev/null || echo UTC)
ExecStartPre=/bin/sh -c 'until curl -sf http://127.0.0.1:$PORT/api/config >/dev/null; do sleep 2; done'
ExecStart=/usr/bin/cog --platform=drm http://127.0.0.1:$PORT/
# WebKit is chatty; keep its messages out of the system log.
StandardOutput=null
StandardError=null
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable adsb-kiosk >/dev/null
  systemctl restart adsb-kiosk
  if dpkg -s chromium >/dev/null 2>&1 || dpkg -s xserver-xorg >/dev/null 2>&1; then
    echo "Chromium and X from the earlier kiosk aren't used any more. To free the space:"
    echo "  sudo apt purge -y chromium xserver-xorg xinit matchbox-window-manager && sudo apt autoremove -y"
  fi
fi

rm -rf "$APP/app.old"
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
say "Done"
echo "Map:       http://${IP:-this-pi}:$PORT/"
echo "Settings:  http://${IP:-this-pi}:$PORT/config"
echo "Logs:      journalctl -u adsb-kiosk-server -f"
[ "$DISPLAY_SETUP" = 1 ] && echo "Display:   sudo systemctl restart adsb-kiosk   (the screen comes up in about 30 seconds)"
exit 0

#!/bin/bash
# NUFiLTER free VPN bot installer / updater.  Usage (as root):  bash install.sh
set -e
DEST=/opt/freevpn_bot
SRC="$(cd "$(dirname "$0")" && pwd)"
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
command -v python3 >/dev/null || { apt-get update -qq && apt-get install -y -qq python3; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' || { echo "python 3.8+ needed"; exit 1; }
command -v openssl >/dev/null || apt-get install -y -qq openssl

mkdir -p "$DEST/data"
if [ "$SRC" != "$DEST" ]; then
  # copy code only; .env and data/ are kept
  (cd "$SRC" && tar cf - --exclude=.env --exclude=data .) | (cd "$DEST" && tar xf -)
fi
cd "$DEST"

if [ ! -f .env ]; then
  echo "=== first-time setup ==="
  read -rsp "Bot token (from @BotFather): " TOKEN; echo
  read -rp  "Your Telegram numeric ID(s), comma separated: " ADMINS
  read -rp  "Free panel URL (e.g. https://panel.example.com): " PURL
  read -rp  "Panel sudo username: " PU
  read -rsp "Panel sudo password: " PP; echo
  read -rp  "Your domain for this bot (not the panel's), e.g. free.example.com: " HOST
  read -rp  "HTTPS port [2096]: " PORT; PORT=${PORT:-2096}
  umask 077
  cat > .env <<EOF
BOT_TOKEN=$TOKEN
ADMIN_IDS=$ADMINS
FREE_PANEL_URL=$PURL
FREE_PANEL_USERNAME=$PU
FREE_PANEL_PASSWORD=$PP
PUBLIC_HOST=$HOST
PORT=$PORT
CHANNEL_ID=@NUFiLTER
CHANNEL_URL=https://t.me/NUFiLTER
SUPPORT_URL=https://t.me/ruyaii
APP_NAME=NF VPN
EOF
  umask 022
fi

HOST=$(grep -E '^PUBLIC_HOST=' .env | cut -d= -f2-)
PORT=$(grep -E '^PORT=' .env | cut -d= -f2-); PORT=${PORT:-2096}
if [ ! -f data/server.pem ]; then
  echo "== making the server certificate (kept forever; the app trusts it)"
  openssl req -x509 -newkey rsa:2048 -nodes -keyout data/server.key -out data/server.pem -days 9000 \
    -subj "/CN=${HOST:-nufilter}" -addext "subjectAltName=DNS:${HOST:-nufilter}" >/dev/null 2>&1
  chmod 600 data/server.key
fi
if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active"; then ufw allow "$PORT"/tcp >/dev/null; fi

cat > /etc/systemd/system/freevpn-bot.service <<EOF
[Unit]
Description=NUFiLTER free VPN bot
After=network-online.target
Wants=network-online.target

[Service]
WorkingDirectory=$DEST
ExecStart=/usr/bin/env python3 -u $DEST/bot.py
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

cat > /usr/local/bin/vpnupdate <<'EOF'
#!/bin/bash
# Installs the newest freevpn_bot*.zip found in /root (upload it there with Termius), then restarts the bot.
set -e
Z=$(ls -t /root/freevpn_bot*.zip 2>/dev/null | head -1)
[ -n "$Z" ] || { echo "no /root/freevpn_bot*.zip found"; exit 1; }
T=$(mktemp -d)
python3 -m zipfile -e "$Z" "$T"
bash "$T/freevpn_bot/install.sh"
rm -rf "$T"
echo "updated from $Z"
EOF
chmod +x /usr/local/bin/vpnupdate
cat > /usr/local/bin/vpncheck <<EOF2
#!/bin/bash
cd $DEST && python3 check.py
EOF2
chmod +x /usr/local/bin/vpncheck
cat > /usr/local/bin/vpnlog <<'EOF'
#!/bin/bash
journalctl -u freevpn-bot -n ${1:-80} --no-pager
EOF
chmod +x /usr/local/bin/vpnlog

systemctl daemon-reload
systemctl enable freevpn-bot >/dev/null 2>&1
systemctl restart freevpn-bot
sleep 4
if systemctl is-active --quiet freevpn-bot; then
  echo "✅ bot is running.  logs: vpnlog   update: vpnupdate"
else
  echo "❌ bot did not start:"; journalctl -u freevpn-bot -n 30 --no-pager
fi

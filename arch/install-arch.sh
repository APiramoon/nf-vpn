#!/usr/bin/env bash
set -euo pipefail

if ! command -v pacman >/dev/null 2>&1; then
    echo "Error: pacman not found. This installer is for Arch Linux / Arch-based distros."
    exit 1
fi

echo "==> Installing dependencies (python, xray, iproute2, nftables, polkit)..."
sudo pacman -S --needed --noconfirm python xray iproute2 nftables polkit

echo "==> Optional: installing GTK/WebKit2 for native window..."
sudo pacman -S --needed --noconfirm python-gobject webkit2gtk-4.1 gtk3 || true

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

echo "==> Installing NF VPN to /usr/lib/nf-vpn and /usr/share/nf-vpn..."
sudo install -dm755 /usr/lib/nf-vpn /usr/share/nf-vpn
sudo cp -r "$SCRIPT_DIR/nf_vpn" /usr/lib/nf-vpn/
sudo install -Dm644 "$REPO_ROOT/vpnui.html" /usr/share/nf-vpn/vpnui.html
sudo cp -r "$REPO_ROOT/appfonts" /usr/share/nf-vpn/

sudo tee /usr/bin/nf-vpn >/dev/null << 'EOF'
#!/bin/sh
PYTHONPATH=/usr/lib/nf-vpn exec python3 -m nf_vpn "$@"
EOF
sudo chmod 755 /usr/bin/nf-vpn

sudo install -Dm644 "$SCRIPT_DIR/nf-vpn.desktop" /usr/share/applications/nf-vpn.desktop
sudo install -Dm644 "$SCRIPT_DIR/nf-vpn.service" /usr/lib/systemd/system/nf-vpn.service

echo "==> Done! Run 'nf-vpn' or launch NF VPN from your application menu."

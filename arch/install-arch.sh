#!/usr/bin/env bash
set -euo pipefail

if ! command -v pacman >/dev/null 2>&1; then
    echo "Error: pacman not found. This installer is for Arch Linux / Arch-based distros."
    exit 1
fi

echo "==> Installing dependencies (python, iproute2, nftables, polkit, curl, unzip)..."
sudo pacman -S --needed --noconfirm python iproute2 nftables polkit curl unzip

if ! command -v xray >/dev/null 2>&1; then
    echo "==> xray not found in PATH; downloading Xray-core from GitHub..."
    ARCH="$(uname -m)"
    case "$ARCH" in
        x86_64|amd64) XRAY_ZIP="Xray-linux-64.zip" ;;
        aarch64|arm64) XRAY_ZIP="Xray-linux-arm64-v8a.zip" ;;
        *) echo "Unsupported architecture: $ARCH"; exit 1 ;;
    esac
    TMP_DIR="$(mktemp -d)"
    curl -fSL "https://github.com/XTLS/Xray-core/releases/latest/download/${XRAY_ZIP}" -o "$TMP_DIR/xray.zip"
    unzip -qo "$TMP_DIR/xray.zip" -d "$TMP_DIR/xray"
    sudo install -Dm755 "$TMP_DIR/xray/xray" /usr/local/bin/xray
    sudo install -dm755 /usr/local/share/xray
    [ -f "$TMP_DIR/xray/geoip.dat" ] && sudo install -Dm644 "$TMP_DIR/xray/geoip.dat" /usr/local/share/xray/geoip.dat
    [ -f "$TMP_DIR/xray/geosite.dat" ] && sudo install -Dm644 "$TMP_DIR/xray/geosite.dat" /usr/local/share/xray/geosite.dat
    rm -rf "$TMP_DIR"
fi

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

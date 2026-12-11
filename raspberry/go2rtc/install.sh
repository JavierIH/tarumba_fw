#!/bin/bash
# Install go2rtc as a service. Run on the Pi from this folder.
set -e

VERSION=v1.10.0

if [ ! -x /usr/local/bin/go2rtc ]; then
    tmp=$(mktemp)
    curl -fsSL -o "$tmp" "https://github.com/AlexxIT/go2rtc/releases/download/$VERSION/go2rtc_linux_arm64"
    sudo install -m 755 "$tmp" /usr/local/bin/go2rtc
    rm "$tmp"
fi

id go2rtc >/dev/null 2>&1 || sudo useradd --system --no-create-home --shell /usr/sbin/nologin --groups video go2rtc

sudo install -d -m 755 /etc/go2rtc
sudo install -m 644 go2rtc.yaml /etc/go2rtc/go2rtc.yaml

# Random RTSP password, created once and kept out of the repo
if [ ! -f /etc/go2rtc/env ]; then
    echo "RTSP_PASSWORD=$(openssl rand -hex 16)" | sudo tee /etc/go2rtc/env >/dev/null
    sudo chmod 600 /etc/go2rtc/env
fi

sudo install -m 644 go2rtc.service /etc/systemd/system/go2rtc.service
sudo install -m 755 camera-watchdog.sh /usr/local/bin/camera-watchdog.sh
sudo install -m 644 camera-watchdog.service /etc/systemd/system/camera-watchdog.service
sudo systemctl daemon-reload
sudo systemctl enable --now go2rtc camera-watchdog
sudo systemctl restart go2rtc camera-watchdog

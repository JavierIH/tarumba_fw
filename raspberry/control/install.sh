#!/bin/bash
# Install the control service. Run on the Pi from this folder.
set -e

sudo apt-get install -y python3-aiohttp python3-serial python3-paho-mqtt

id tarumba >/dev/null 2>&1 || sudo useradd --system --no-create-home --shell /usr/sbin/nologin --groups dialout tarumba

sudo install -d -m 755 /opt/tarumba/control/static/fonts
sudo install -m 644 tarumba_control.py mqtt_bridge.py /opt/tarumba/control/
sudo install -m 644 static/index.html /opt/tarumba/control/static/
sudo install -m 644 static/fonts/* /opt/tarumba/control/static/fonts/

# Random web password, created once and kept out of the repo
sudo install -d -m 755 /etc/tarumba
if [ ! -f /etc/tarumba/env ]; then
    echo "WEB_PASSWORD=$(openssl rand -base64 12)" | sudo tee /etc/tarumba/env >/dev/null
    sudo chmod 600 /etc/tarumba/env
fi
# For Home Assistant add MQTT_HOST, MQTT_USER and MQTT_PASSWORD to /etc/tarumba/env

sudo install -m 644 tarumba-control.service /etc/systemd/system/tarumba-control.service
sudo systemctl daemon-reload
sudo systemctl enable --now tarumba-control
sudo systemctl restart tarumba-control

#!/bin/bash
# Bring the webcam back when go2rtc cannot read it.
# The Pi USB controller (dwc2) sometimes hangs and the camera gives no frames;
# rebinding the controller driver recovers it without a reboot. WiFi is not on USB.
CTRL=3f980000.usb
MIN_INTERVAL=120   # s between resets
last=0

journalctl -u go2rtc -f -n 0 -o cat | while read -r line; do
    [[ "$line" == *"[exec] timeout"* ]] || continue
    now=$(date +%s)
    (( now - last < MIN_INTERVAL )) && continue
    last=$now
    echo "camera not responding, resetting the usb controller"
    systemctl stop go2rtc
    echo "$CTRL" > /sys/bus/platform/drivers/dwc2/unbind
    sleep 3
    echo "$CTRL" > /sys/bus/platform/drivers/dwc2/bind
    sleep 8
    systemctl start go2rtc
done

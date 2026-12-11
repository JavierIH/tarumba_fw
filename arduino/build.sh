#!/bin/bash
# Build and flash the Arduino from the Raspberry Pi GPIO. Run on the Pi from this folder.
set -e
pio run && sudo avrdude -p m328pb -C +avrdude_gpio.conf -c pi_1 -v -U flash:w:.pio/build/nanoatmega328/firmware.hex:i

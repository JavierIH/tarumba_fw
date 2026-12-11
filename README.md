# tarumba

Teleoperated surveillance robot built from a Taurus Striker Mini robot vacuum: a Raspberry Pi 3B+ for video and remote control, and an Arduino Nano for the hardware.

- `arduino/`: firmware for the Nano (PlatformIO). Motors, gyro and battery, JSON over serial with the Pi. Flash it from the Pi with `./build.sh`.
- `raspberry/`: software for the Pi.
  - `go2rtc/`: camera streaming (WebRTC and RTSP).
  - `control/`: web page to drive the robot, with live video, deadman stop and battery alarm.

Each folder has its own `install.sh`, which is run on the Pi from that folder.

## Serial protocol (115200, one JSON per line)

Pi to Arduino:

- `{"drive":{"v":-255..255,"w":deg/s}}` drive with the gyro holding the heading (w > 0 turns left)
- `{"motors":{"left":-255..255,"right":-255..255}}` raw wheel power, no gyro
- `{"gains":{"ff":x,"kp":x,"kh":x}}` tune the heading control (not saved)

The motors stop if no command arrives for 500 ms.

Arduino to Pi, every 100 ms: `{"bat":mV,"gz":deg/s,"he":deg,"mot":0|1}`, plus `{"boot":1,"mpu":0|1}` at startup.

#!/usr/bin/env python3
"""Tarumba control service.

Serves the driving page, forwards joystick input to the Arduino as drive
commands, proxies the WebRTC video from go2rtc and watches the battery.

Safety: the browser sends input every 100 ms. If it stops (tab closed,
network lost, page hidden) the robot is told to stop instead of keeping
the last speed. The Arduino also stops by itself after 500 ms of silence.
"""
import asyncio
import base64
import hmac
import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path

import serial
from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType, web

SERIAL_PORT = os.environ.get("SERIAL_PORT", "/dev/serial0")
HTTP_PORT = int(os.environ.get("HTTP_PORT", "8080"))
WEB_USER = os.environ.get("WEB_USER", "tarumba")
WEB_PASSWORD = os.environ["WEB_PASSWORD"]
GO2RTC_URL = os.environ.get("GO2RTC_URL", "http://127.0.0.1:1984")
STREAM = os.environ.get("STREAM", "tarumba")

MAX_V = int(os.environ.get("MAX_V", "180"))          # pwm, -255..255
MAX_W = float(os.environ.get("MAX_W", "90"))         # deg/s
BAT_LOW_MV = int(os.environ.get("BAT_LOW_MV", "10500"))
BAT_CRITICAL_MV = int(os.environ.get("BAT_CRITICAL_MV", "10000"))
BAT_HYSTERESIS_MV = 200

CMD_PERIOD = 0.1       # s between commands to the Arduino
DEADMAN = 0.3          # s without input before stopping
RELEASE = 2.0          # s without input before another client can drive
TELEMETRY_STALE = 1.0  # s without telemetry before the link is down

STATIC = Path(__file__).parent / "static"
log = logging.getLogger("tarumba")


class Robot:
    """Serial link to the Arduino and the latest telemetry."""

    def __init__(self, port):
        self.ser = serial.Serial(port, 115200, timeout=0.5)
        self.lock = threading.Lock()
        self.telemetry = {}
        self.rx_time = 0.0
        self.bat_avg = None
        self.bat_state = "ok"   # ok, low, critical
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        while True:
            try:
                raw = self.ser.readline()
            except serial.SerialException as e:
                log.error("serial read failed: %s", e)
                time.sleep(1)
                continue
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if "boot" in msg:
                log.info("arduino boot %s", msg)
                continue
            if "bat" in msg:
                self.telemetry = msg
                self.rx_time = time.monotonic()
                self._update_battery(msg["bat"])

    def _update_battery(self, mv):
        # About 10 s average so motor current spikes do not trigger the alarm
        self.bat_avg = mv if self.bat_avg is None else self.bat_avg + 0.01 * (mv - self.bat_avg)
        avg = self.bat_avg
        state = self.bat_state
        if avg < BAT_CRITICAL_MV:
            state = "critical"
        elif avg < BAT_LOW_MV:
            if state != "critical" or avg > BAT_CRITICAL_MV + BAT_HYSTERESIS_MV:
                state = "low"
        elif avg > BAT_LOW_MV + BAT_HYSTERESIS_MV:
            state = "ok"
        if state != self.bat_state:
            level = logging.INFO if state == "ok" else logging.WARNING
            log.log(level, "battery %s: %.2f V", state, avg / 1000)
            self.bat_state = state

    def send(self, msg):
        data = (json.dumps(msg, separators=(",", ":")) + "\n").encode()
        with self.lock:
            self.ser.write(data)

    def drive(self, v, w):
        self.send({"drive": {"v": v, "w": w}})

    def stop(self):
        self.drive(0, 0)

    def link_ok(self):
        return time.monotonic() - self.rx_time < TELEMETRY_STALE

    def status(self):
        t = self.telemetry
        return {
            "link": self.link_ok(),
            "bat": round(self.bat_avg / 1000, 2) if self.bat_avg else None,
            "bat_state": self.bat_state,
            "gz": t.get("gz"),
            "mot": t.get("mot"),
        }


THROTTLED = Path("/sys/devices/platform/soc/soc:firmware/get_throttled")
CPU_TEMP = Path("/sys/class/thermal/thermal_zone0/temp")


def system_status():
    """Pi power and temperature. Undervoltage here means the 5 V rail is too low."""
    status = {}
    try:
        bits = int(THROTTLED.read_text().strip(), 16)
        status["undervolt"] = bool(bits & 0x1)
        status["undervolt_seen"] = bool(bits & 0x10000)
        status["throttled"] = bool(bits & 0x6)
    except (OSError, ValueError):
        pass
    try:
        status["temp"] = round(int(CPU_TEMP.read_text()) / 1000, 1)
    except (OSError, ValueError):
        pass
    return status


class Driver:
    """Only one browser drives at a time. Its input must keep arriving."""

    def __init__(self, robot):
        self.robot = robot
        self.owner = None
        self.input_time = 0.0
        self.v = 0
        self.w = 0.0
        self.moving = False

    def input(self, ws, x, y):
        now = time.monotonic()
        if self.owner is not ws and self.owner is not None and now - self.input_time < RELEASE:
            return False
        if self.owner is not ws:
            log.info("driver: %s", ws.remote)
        self.owner = ws
        self.input_time = now
        x = max(-1.0, min(1.0, float(x)))
        y = max(-1.0, min(1.0, float(y)))
        self.v = int(round(y * MAX_V))
        self.w = round(-x * MAX_W, 1)   # joystick right = turn right = negative w
        return True

    def release(self, ws):
        if self.owner is ws:
            self.owner = None
            self.v, self.w = 0, 0.0

    def is_owner(self, ws):
        return self.owner is ws

    async def run(self):
        while True:
            await asyncio.sleep(CMD_PERIOD)
            active = self.owner is not None and time.monotonic() - self.input_time < DEADMAN
            try:
                if active and (self.v or self.w):
                    self.robot.drive(self.v, self.w)
                    self.moving = True
                elif self.moving:
                    self.robot.stop()
                    self.moving = False
            except serial.SerialException as e:
                log.error("serial write failed: %s", e)


# --- web ---

SESSION = secrets.token_urlsafe(32)


def check_basic(header):
    if not header or not header.startswith("Basic "):
        return False
    try:
        user, _, password = base64.b64decode(header[6:]).decode().partition(":")
    except ValueError:
        return False
    return hmac.compare_digest(user.encode(), WEB_USER.encode()) & \
        hmac.compare_digest(password.encode(), WEB_PASSWORD.encode())


@web.middleware
async def auth(request, handler):
    cookie_ok = hmac.compare_digest(request.cookies.get("session", "").encode(), SESSION.encode())
    if not cookie_ok and not check_basic(request.headers.get("Authorization")):
        return web.Response(status=401, headers={"WWW-Authenticate": 'Basic realm="tarumba"'})
    response = await handler(request)
    if not cookie_ok and isinstance(response, web.Response):
        response.set_cookie("session", SESSION, httponly=True, samesite="Strict")
    return response


def same_origin(request):
    origin = request.headers.get("Origin")
    return origin is None or origin.split("://", 1)[-1] == request.host


async def index(request):
    return web.FileResponse(STATIC / "index.html")


async def webrtc(request):
    """Pass the browser's SDP offer to go2rtc and return its answer."""
    if not same_origin(request):
        raise web.HTTPForbidden()
    offer = await request.text()
    try:
        async with ClientSession(timeout=ClientTimeout(total=10)) as session:
            async with session.post(f"{GO2RTC_URL}/api/webrtc", params={"src": STREAM}, data=offer) as r:
                answer = await r.text()
                return web.Response(status=r.status, text=answer, content_type="application/sdp")
    except (ClientError, asyncio.TimeoutError) as e:
        log.error("go2rtc: %s", e)
        raise web.HTTPBadGateway()


async def ws_handler(request):
    if not same_origin(request):
        raise web.HTTPForbidden()
    robot, driver = request.app["robot"], request.app["driver"]
    ws = web.WebSocketResponse(heartbeat=5)
    await ws.prepare(request)
    ws.remote = request.remote

    async def push_status():
        while not ws.closed:
            status = robot.status()
            status.update(system_status())
            status["max_v"], status["max_w"] = MAX_V, MAX_W
            status["driver"] = driver.is_owner(ws)
            status["busy"] = driver.owner is not None and not status["driver"]
            await ws.send_json(status)
            await asyncio.sleep(0.2)

    pusher = asyncio.create_task(push_status())
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT:
                continue
            try:
                data = json.loads(msg.data)
                driver.input(ws, data["x"], data["y"])
            except (ValueError, KeyError, TypeError):
                continue
    finally:
        pusher.cancel()
        driver.release(ws)
    return ws


async def start_background(app):
    app["driver_task"] = asyncio.create_task(app["driver"].run())


async def stop_robot(app):
    app["driver_task"].cancel()
    app["robot"].stop()


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    robot = Robot(SERIAL_PORT)
    robot.stop()

    app = web.Application(middlewares=[auth])
    app["robot"] = robot
    app["driver"] = Driver(robot)
    app.router.add_get("/", index)
    app.router.add_get("/ws", ws_handler)
    app.router.add_post("/api/webrtc", webrtc)
    app.router.add_static("/static/", STATIC)
    app.on_startup.append(start_background)
    app.on_cleanup.append(stop_robot)
    web.run_app(app, port=HTTP_PORT, access_log=None)


if __name__ == "__main__":
    main()

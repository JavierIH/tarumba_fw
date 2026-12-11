"""Publishes the robot state to Home Assistant over MQTT, with discovery.

Entities appear under one device, "Tarumba". The state is one retained JSON
on tarumba/state; tarumba/status says online/offline (last will).
"""
import json
import logging

import paho.mqtt.client as mqtt

log = logging.getLogger("tarumba.mqtt")

BASE = "tarumba"
STATE_TOPIC = f"{BASE}/state"
STATUS_TOPIC = f"{BASE}/status"
DISCOVERY = "homeassistant"

DEVICE = {
    "identifiers": ["tarumba"],
    "name": "Tarumba",
    "model": "Taurus Striker Mini, Raspberry Pi 3B+ and Arduino Nano",
    "manufacturer": "JavierIH",
}

# (component, key, config)
ENTITIES = [
    ("sensor", "battery_voltage", {
        "name": "Battery voltage", "device_class": "voltage", "unit_of_measurement": "V",
        "state_class": "measurement", "suggested_display_precision": 2,
        "value_template": "{{ value_json.bat }}"}),
    ("sensor", "battery", {
        "name": "Battery", "device_class": "battery", "unit_of_measurement": "%",
        "state_class": "measurement", "value_template": "{{ value_json.bat_pct }}"}),
    ("binary_sensor", "battery_low", {
        "name": "Battery low", "device_class": "battery",
        "value_template": "{{ 'ON' if value_json.bat_state != 'ok' else 'OFF' }}"}),
    ("binary_sensor", "battery_critical", {
        "name": "Battery critical", "device_class": "problem",
        "value_template": "{{ 'ON' if value_json.bat_state == 'critical' else 'OFF' }}"}),
    ("sensor", "cpu_temperature", {
        "name": "CPU temperature", "device_class": "temperature", "unit_of_measurement": "°C",
        "state_class": "measurement", "entity_category": "diagnostic",
        "value_template": "{{ value_json.temp }}"}),
    ("binary_sensor", "undervoltage", {
        "name": "Pi undervoltage", "device_class": "problem", "entity_category": "diagnostic",
        "value_template": "{{ 'ON' if value_json.undervolt_seen else 'OFF' }}"}),
    ("binary_sensor", "arduino", {
        "name": "Arduino link", "device_class": "connectivity", "entity_category": "diagnostic",
        "value_template": "{{ 'ON' if value_json.link else 'OFF' }}"}),
    ("binary_sensor", "moving", {
        "name": "Motors", "device_class": "running",
        "value_template": "{{ 'ON' if value_json.mot else 'OFF' }}"}),
    ("binary_sensor", "operator", {
        "name": "Operator connected", "device_class": "occupancy",
        "value_template": "{{ 'ON' if value_json.operator else 'OFF' }}"}),
]


class MqttBridge:
    def __init__(self, host, user, password, port=1883):
        self.client = mqtt.Client(client_id="tarumba")
        self.client.username_pw_set(user, password)
        self.client.will_set(STATUS_TOPIC, "offline", retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = lambda c, u, rc: log.warning("disconnected (%s)", rc)
        self.client.reconnect_delay_set(1, 60)
        self.client.connect_async(host, port, keepalive=30)
        self.client.loop_start()

    def _on_connect(self, client, userdata, flags, rc):
        if rc != 0:
            log.error("connect refused: %s", mqtt.connack_string(rc))
            return
        log.info("connected")
        for component, key, config in ENTITIES:
            payload = dict(config, unique_id=f"tarumba_{key}", object_id=f"tarumba_{key}",
                           state_topic=STATE_TOPIC, availability_topic=STATUS_TOPIC, device=DEVICE)
            client.publish(f"{DISCOVERY}/{component}/tarumba/{key}/config",
                           json.dumps(payload), retain=True)
        client.publish(STATUS_TOPIC, "online", retain=True)

    def publish(self, state):
        if self.client.is_connected():
            self.client.publish(STATE_TOPIC, json.dumps(state), retain=True)

    def close(self):
        self.client.publish(STATUS_TOPIC, "offline", retain=True)
        self.client.disconnect()
        self.client.loop_stop()

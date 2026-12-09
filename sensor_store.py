import json
import math
import os
import threading
import time
from datetime import datetime, timezone
import paho.mqtt.client as mqtt

DEFAULT_BROKER = os.getenv("MQTT_BROKER", "192.168.232.253")
DEFAULT_PORT = int(os.getenv("MQTT_PORT", "1883"))

TOPICS = [
    "arduino/thermo",
    "arduino/distance",
    "arduino/knob",
    "arduino/movement",
    "arduino/buttons",
]

TOPIC_META = {
    "arduino/thermo": {"label": "Thermo & Humidity", "unit": "°C"},
    "arduino/distance": {"label": "Ultrasonic Distance", "unit": "mm"},
    "arduino/knob": {"label": "Rotary Knob", "unit": "pos"},
    "arduino/movement": {"label": "IMU Motion (6-Axis)", "unit": "g / deg"},
    "arduino/buttons": {"label": "Push Buttons (A/B/C)", "unit": "state"},
}


def _has_invalid_number(obj):
    if isinstance(obj, float):
        return math.isnan(obj) or math.isinf(obj)
    if isinstance(obj, dict):
        return any(_has_invalid_number(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_invalid_number(v) for v in obj)
    return False


def _format_summary(topic, data):
    if not isinstance(data, dict):
        return str(data)
    if topic == "arduino/thermo" and "temperature" in data:
        hum = f" | {data['humidity']}%" if "humidity" in data else ""
        return f"{data['temperature']} °C{hum}"
    if topic == "arduino/distance":
        if "distance_mm" in data:
            return f"{data['distance_mm']} mm"
        if "distance" in data:
            return f"{data['distance']} cm"
    if topic == "arduino/movement":
        if "x" in data:
            return f"X:{data.get('x')} Y:{data.get('y')} Z:{data.get('z')}"
        if "pitch" in data or "roll" in data:
            return f"Pitch:{data.get('pitch')} Roll:{data.get('roll')}"
    if topic == "arduino/knob" and "value" in data:
        state = "PRESSED" if data.get("pressed") else "Released"
        return f"{data['value']} ({state})"
    if topic == "arduino/buttons" and any(k in data for k in ("A", "B", "C")):
        active = [k for k in ("A", "B", "C") if data.get(k)]
        return "Pressed: " + ", ".join(active) if active else "None pressed"
    for key in ("distance_mm", "distance", "value", "temp", "motion"):
        if key in data:
            return str(data[key])
    return str(next(iter(data.values())))


class SensorStore:
    def __init__(self, broker=DEFAULT_BROKER, port=DEFAULT_PORT):
        self._lock = threading.Lock()
        self.broker = broker
        self.port = port
        self.connected = False
        self.last_error = None
        self.last_connected_at = None
        self.malformed_count = 0
        self.unsupported_count = 0
        self.recent_events = []
        self.thermo_history = []
        self.sensors = {
            topic: {
                "topic": topic,
                "label": TOPIC_META[topic]["label"],
                "unit": TOPIC_META[topic]["unit"],
                "value": None,
                "fields": {},
                "updated_at": None,
                "count": 0,
            }
            for topic in TOPICS
        }

    def set_connected(self, status, error=None):
        with self._lock:
            self.connected = bool(status)
            self.last_error = str(error) if error else None
            if status:
                self.last_connected_at = datetime.now(timezone.utc).isoformat()

    def process_message(self, topic, payload):
        if topic not in self.sensors:
            with self._lock:
                self.unsupported_count += 1
            return False

        if payload is None:
            with self._lock:
                self.malformed_count += 1
            return False

        try:
            text = payload.decode("utf-8").strip() if isinstance(payload, bytes) else str(payload).strip()
        except UnicodeDecodeError:
            with self._lock:
                self.malformed_count += 1
            return False

        if not text:
            with self._lock:
                self.malformed_count += 1
            return False

        try:
            parsed = json.loads(text)
            if parsed is None or isinstance(parsed, list) or _has_invalid_number(parsed):
                with self._lock:
                    self.malformed_count += 1
                return False
            if isinstance(parsed, dict) and len(parsed) == 0:
                with self._lock:
                    self.malformed_count += 1
                return False
        except json.JSONDecodeError:
            if text.startswith("{") or text.startswith("["):
                with self._lock:
                    self.malformed_count += 1
                return False
            lower = text.lower()
            if lower in ("true", "false"):
                parsed = lower == "true"
            else:
                try:
                    num = float(text)
                    if math.isnan(num) or math.isinf(num):
                        with self._lock:
                            self.malformed_count += 1
                        return False
                    parsed = int(num) if num.is_integer() else num
                except ValueError:
                    with self._lock:
                        self.malformed_count += 1
                    return False

        summary = _format_summary(topic, parsed)
        fields = dict(parsed) if isinstance(parsed, dict) else {"value": parsed}
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()

        with self._lock:
            entry = self.sensors[topic]
            entry["value"] = summary
            entry["fields"] = fields
            entry["updated_at"] = now_iso
            entry["count"] += 1

            if topic == "arduino/thermo" and isinstance(parsed, dict) and "temperature" in parsed:
                try:
                    temp_val = float(parsed["temperature"])
                    self.thermo_history.append({
                        "time": now.strftime("%H:%M:%S"),
                        "temperature": temp_val,
                    })
                    self.thermo_history = self.thermo_history[-30:]
                except (TypeError, ValueError):
                    pass

            self.recent_events.insert(0, {
                "topic": topic,
                "value": summary,
                "fields": fields,
                "timestamp": now_iso,
            })
            self.recent_events = self.recent_events[:15]

        return True

    def get_snapshot(self):
        with self._lock:
            return {
                "status": {
                    "connected": self.connected,
                    "broker": f"{self.broker}:{self.port}",
                    "last_connected_at": self.last_connected_at,
                    "last_error": self.last_error,
                    "malformed_count": self.malformed_count,
                    "unsupported_count": self.unsupported_count,
                },
                "sensors": {k: dict(v) for k, v in self.sensors.items()},
                "thermo_history": list(self.thermo_history),
                "recent_events": list(self.recent_events),
            }


class MQTTWorker:
    def __init__(self, store):
        self.store = store
        self._started = False
        self._lock = threading.Lock()
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.reconnect_delay_set(min_delay=1, max_delay=10)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            self.store.set_connected(True)
            for topic in TOPICS:
                client.subscribe(topic)
        else:
            self.store.set_connected(False, f"Connect code: {reason_code}")

    def _on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self.store.set_connected(False, f"Disconnected ({reason_code})")

    def _on_message(self, client, userdata, msg):
        self.store.process_message(msg.topic, msg.payload)

    def start(self):
        with self._lock:
            if self._started:
                return
            self._started = True

        def _runner():
            while True:
                try:
                    self.client.connect(self.store.broker, self.store.port, keepalive=30)
                    self.client.loop_forever()
                except Exception as exc:
                    self.store.set_connected(False, exc)
                    time.sleep(3)

        threading.Thread(target=_runner, daemon=True).start()

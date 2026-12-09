import json
import time
import paho.mqtt.client as mqtt

BROKER = "192.168.232.253"
PORT = 1883
TOPICS = [
    "arduino/thermo",
    "arduino/distance",
    "arduino/knob",
    "arduino/movement",
    "arduino/buttons",
]

seen = {}

def on_connect(client, userdata, flags, reason_code, properties):
    print(f"[CONNECTED] {BROKER}:{PORT} (reason={reason_code})")
    for t in TOPICS:
        client.subscribe(t)

def on_message(client, userdata, msg):
    raw = msg.payload.decode("utf-8", errors="replace").strip()
    try:
        parsed = json.loads(raw)
        kind = f"JSON ({type(parsed).__name__})"
    except Exception:
        parsed = raw
        kind = "RAW TEXT"
    seen[msg.topic] = (kind, parsed)
    print(f"[{msg.topic}] ({kind}) -> {parsed}")

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.on_connect = on_connect
client.on_message = on_message

print(f"Connecting to {BROKER}:{PORT}... Press Ctrl+C to stop.")
client.connect(BROKER, PORT, keepalive=30)
client.loop_start()

try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    print("\n--- SUMMARY ---")
    for topic, (kind, sample) in seen.items():
        print(f"{topic:20s} | {kind:15s} | {sample}")
finally:
    client.loop_stop()
    client.disconnect()
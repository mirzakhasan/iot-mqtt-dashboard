import os
import threading

os.environ["AUTO_START_MQTT"] = "false"

from app import app
from sensor_store import SensorStore, TOPICS


def test_real_arduino_five_topics_payloads():
    s = SensorStore()
    assert s.process_message("arduino/thermo", b'{"temperature":23.59,"humidity":38.98}')
    assert s.process_message("arduino/distance", b'{"distance_mm":429}')
    assert s.process_message("arduino/knob", b'{"value":-6,"pressed":false}')
    assert s.process_message("arduino/movement", b'{"x":0.008,"y":0.004,"z":1.008,"roll":0.37,"pitch":0.55,"yaw":0.00}')
    assert s.process_message("arduino/buttons", b'{"A":true,"B":false,"C":true}')

    snap = s.get_snapshot()
    sensors = snap["sensors"]
    assert "23.59" in sensors["arduino/thermo"]["value"]
    assert len(snap["thermo_history"]) == 1
    assert sensors["arduino/distance"]["value"] == "429 mm"
    assert "-6" in sensors["arduino/knob"]["value"]
    assert sensors["arduino/movement"]["fields"]["pitch"] == 0.55
    assert "A, C" in sensors["arduino/buttons"]["value"]


def test_scalar_payload_processing():
    s = SensorStore()
    assert s.process_message("arduino/distance", b"245")
    assert s.process_message("arduino/knob", b"100")
    snap = s.get_snapshot()["sensors"]
    assert snap["arduino/distance"]["value"] == "245"
    assert snap["arduino/knob"]["value"] == "100"


def test_invalid_and_malformed_messages():
    s = SensorStore()
    assert s.process_message("arduino/thermo", b'{"broken_json": ') is False
    assert s.process_message("arduino/distance", b"") is False
    assert s.process_message("arduino/knob", b"\xff\xfe\xfd") is False
    assert s.process_message("arduino/movement", b"null") is False
    assert s.process_message("arduino/buttons", b"{}") is False
    assert s.process_message("arduino/thermo", b"NaN") is False
    assert s.get_snapshot()["status"]["malformed_count"] == 6


def test_unsupported_mqtt_topics():
    s = SensorStore()
    assert s.process_message("arduino/unknown", b'{"val": 1}') is False
    assert s.process_message("other/topic", b"123") is False
    snap = s.get_snapshot()
    assert snap["status"]["unsupported_count"] == 2
    assert set(snap["sensors"].keys()) == set(TOPICS)


def test_thread_safe_concurrent_updates():
    s = SensorStore()

    def worker_fn(idx):
        for i in range(25):
            s.process_message("arduino/knob", f'{{"value": {idx * 100 + i}, "pressed": false}}'.encode())

    threads = [threading.Thread(target=worker_fn, args=(t,)) for t in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert s.get_snapshot()["sensors"]["arduino/knob"]["count"] == 100


def test_flask_dashboard_and_json_api():
    client = app.test_client()
    home = client.get("/")
    assert home.status_code == 200
    html = home.get_data(as_text=True)
    for topic in TOPICS:
        assert topic in html

    api = client.get("/api/sensors")
    assert api.status_code == 200
    payload = api.get_json()
    assert "status" in payload and len(payload["sensors"]) == 5

    status_resp = client.get("/api/status")
    assert status_resp.status_code == 200
    assert "connected" in status_resp.get_json()
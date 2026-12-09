import os
from flask import Flask, jsonify, render_template_string
from sensor_store import MQTTWorker, SensorStore

app = Flask(__name__)
store = SensorStore()
worker = MQTTWorker(store)

if os.getenv("AUTO_START_MQTT", "true").lower() == "true":
    worker.start()

DASHBOARD_HTML = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Real-Time IoT Monitoring Dashboard</title>
  <style>
    body { font-family: Arial, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 24px; }
    .container { max-width: 1140px; margin: 0 auto; }
    .header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 16px; }
    .badge { padding: 8px 14px; border-radius: 999px; font-weight: bold; font-size: 14px; }
    .connected { background: #14532d; color: #86efac; border: 1px solid #22c55e; }
    .disconnected { background: #7f1d1d; color: #fca5a5; border: 1px solid #ef4444; }
    .meta { color: #94a3b8; font-size: 14px; margin-bottom: 20px; }
    .chart-box { background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 16px; margin-bottom: 22px; }
    .chart-title { font-size: 14px; color: #38bdf8; font-weight: bold; margin-bottom: 8px; }
    canvas { width: 100%; height: 190px; display: block; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 16px; margin-bottom: 28px; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 18px; }
    .topic { color: #38bdf8; font-size: 13px; font-family: monospace; }
    .label { font-size: 16px; font-weight: bold; margin: 6px 0 12px; }
    .value { font-size: 22px; font-weight: bold; color: #f8fafc; }
    .details { font-size: 12px; color: #cbd5e1; margin-top: 10px; font-family: monospace; word-break: break-word; }
    .time { font-size: 12px; color: #64748b; margin-top: 6px; }
    table { width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 10px; overflow: hidden; }
    th, td { padding: 10px 14px; border-bottom: 1px solid #334155; text-align: left; font-size: 13px; }
    th { background: #0f172a; color: #94a3b8; }
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>Arduino UNO R4 WiFi — Real-Time IoT Dashboard</h1>
      <span id="conn-badge" class="badge disconnected">MQTT: Disconnected</span>
    </div>
    <div class="meta">
      Broker: <strong id="broker-addr">{{ snapshot.status.broker }}</strong> |
      Malformed ignored: <strong id="malformed-count">{{ snapshot.status.malformed_count }}</strong> |
      Unsupported ignored: <strong id="unsupported-count">{{ snapshot.status.unsupported_count }}</strong>
      <span id="last-error"></span>
    </div>

    <div class="chart-box">
      <div class="chart-title">Live Temperature Chart (°C) — Real-Time Stream</div>
      <canvas id="temp-chart" width="1080" height="190"></canvas>
    </div>

    <div class="grid">
      {% for topic, s in snapshot.sensors.items() %}
      <div class="card">
        <div class="topic">{{ topic }}</div>
        <div class="label">{{ s.label }}</div>
        <div class="value" id="val-{{ topic.replace('/', '-') }}">No data</div>
        <div class="details" id="fields-{{ topic.replace('/', '-') }}">Waiting for sensor stream...</div>
        <div class="time" id="time-{{ topic.replace('/', '-') }}">Messages: 0</div>
      </div>
      {% endfor %}
    </div>

    <h3>Live Incoming Sensor Stream</h3>
    <table>
      <thead>
        <tr><th>Timestamp (UTC)</th><th>Topic</th><th>Summary</th><th>Raw JSON Fields</th></tr>
      </thead>
      <tbody id="events-body">
        <tr><td colspan="4">Waiting for incoming MQTT packets...</td></tr>
      </tbody>
    </table>
  </div>

  <script>
    function drawChart(history) {
      const canvas = document.getElementById('temp-chart');
      const ctx = canvas.getContext('2d');
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);

      ctx.strokeStyle = '#334155';
      ctx.lineWidth = 1;
      for (let i = 1; i <= 4; i++) {
        const y = (h / 5) * i;
        ctx.beginPath();
        ctx.moveTo(45, y);
        ctx.lineTo(w - 15, y);
        ctx.stroke();
      }

      if (!history || history.length === 0) {
        ctx.fillStyle = '#94a3b8';
        ctx.font = '14px Arial';
        ctx.fillText('Waiting for arduino/thermo temperature readings...', 60, h / 2);
        return;
      }

      const temps = history.map(p => p.temperature);
      let minT = Math.min(...temps) - 0.5;
      let maxT = Math.max(...temps) + 0.5;
      if (maxT - minT < 1) { minT -= 0.5; maxT += 0.5; }

      ctx.fillStyle = '#94a3b8';
      ctx.font = '12px monospace';
      ctx.fillText(maxT.toFixed(1) + '°', 4, 24);
      ctx.fillText(minT.toFixed(1) + '°', 4, h - 18);

      const left = 52, right = w - 20, top = 18, bottom = h - 24;
      const stepX = history.length > 1 ? (right - left) / (history.length - 1) : 0;

      ctx.strokeStyle = '#38bdf8';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      history.forEach((pt, idx) => {
        const x = left + idx * stepX;
        const norm = (pt.temperature - minT) / (maxT - minT);
        const y = bottom - norm * (bottom - top);
        if (idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke();

      history.forEach((pt, idx) => {
        const x = left + idx * stepX;
        const norm = (pt.temperature - minT) / (maxT - minT);
        const y = bottom - norm * (bottom - top);
        ctx.fillStyle = '#22c55e';
        ctx.beginPath();
        ctx.arc(x, y, 4, 0, Math.PI * 2);
        ctx.fill();
        if (idx % Math.ceil(history.length / 8) === 0 || idx === history.length - 1) {
          ctx.fillStyle = '#94a3b8';
          ctx.font = '11px monospace';
          ctx.fillText(pt.time, x - 24, h - 5);
        }
      });
    }

    async function refreshDashboard() {
      try {
        const res = await fetch('/api/sensors');
        if (!res.ok) return;
        const data = await res.json();

        const badge = document.getElementById('conn-badge');
        if (data.status.connected) {
          badge.textContent = 'MQTT: Connected';
          badge.className = 'badge connected';
        } else {
          badge.textContent = 'MQTT: Disconnected (Reconnecting...)';
          badge.className = 'badge disconnected';
        }

        document.getElementById('broker-addr').textContent = data.status.broker;
        document.getElementById('malformed-count').textContent = data.status.malformed_count;
        document.getElementById('unsupported-count').textContent = data.status.unsupported_count;
        document.getElementById('last-error').textContent = data.status.last_error ? ` | ${data.status.last_error}` : '';

        drawChart(data.thermo_history);

        for (const [topic, s] of Object.entries(data.sensors)) {
          const slug = topic.replace('/', '-');
          document.getElementById('val-' + slug).textContent = s.value !== null ? s.value : 'No data';
          document.getElementById('fields-' + slug).textContent = Object.keys(s.fields).length ? JSON.stringify(s.fields) : 'Waiting for sensor stream...';
          document.getElementById('time-' + slug).textContent = s.updated_at ? `Updated: ${s.updated_at} (#${s.count})` : 'Messages: 0';
        }

        const tbody = document.getElementById('events-body');
        if (data.recent_events.length > 0) {
          tbody.innerHTML = data.recent_events.map(ev =>
            `<tr><td>${ev.timestamp}</td><th>${ev.topic}</th><td>${ev.value}</td><td>${JSON.stringify(ev.fields)}</td></tr>`
          ).join('');
        }
      } catch (e) {
        console.error(e);
      }
    }
    setInterval(refreshDashboard, 1000);
    refreshDashboard();
  </script>
</body>
</html>
"""


@app.route("/", methods=["GET"])
def dashboard():
    return render_template_string(DASHBOARD_HTML, snapshot=store.get_snapshot())


@app.route("/api/sensors", methods=["GET"])
def api_sensors():
    return jsonify(store.get_snapshot())


@app.route("/api/status", methods=["GET"])
def api_status():
    return jsonify(store.get_snapshot()["status"])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, use_reloader=False)

from flask import Flask, render_template, jsonify
import platform, subprocess, re, socket, sqlite3, threading, time, urllib.request
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "wifi_history.db"
PING_HOST = "8.8.8.8"
app = Flask(__name__, template_folder="templates", static_folder="static")
IS_WINDOWS = platform.system() == "Windows"
measure_lock = threading.Lock()   # only one ping/netsh measurement at a time


def run_command(command, timeout=15):
    try:
        kwargs = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout,
                                errors="replace", encoding="oem" if IS_WINDOWS else "utf-8", **kwargs)
        return result.stdout + "\n" + result.stderr
    except (OSError, subprocess.TimeoutExpired):
        return ""


def get_wifi_details():
    details = {"ssid": "Unavailable", "signal": None, "channel": "Unavailable"}
    if platform.system() == "Windows":
        output = run_command(["netsh", "wlan", "show", "interfaces"])
        for line in output.splitlines():
            line = line.strip()
            if re.match(r"^SSID\s*:", line, re.I) and not re.match(r"^BSSID\s*:", line, re.I):
                value = line.split(":", 1)[1].strip()
                if value: details["ssid"] = value
            elif re.match(r"^Signal\s*:", line, re.I):
                m = re.search(r"(\d+)\s*%", line)
                if m: details["signal"] = int(m.group(1))
            elif re.match(r"^Channel\s*:", line, re.I):
                value = line.split(":", 1)[1].strip()
                if value: details["channel"] = value
    elif platform.system() == "Linux":
        output = run_command(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL,CHAN", "dev", "wifi"])
        for line in output.splitlines():
            if line.startswith("yes:"):
                parts = line.split(":")
                if len(parts) >= 4:
                    details["ssid"] = parts[1] or "Unavailable"
                    try: details["signal"] = int(parts[2])
                    except ValueError: pass
                    details["channel"] = parts[3] or "Unavailable"
                break
    return details


def get_local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((PING_HOST, 80))
            return sock.getsockname()[0]
    except OSError:
        return "Unavailable"


def measure_connection():
    flag = "-n" if platform.system() == "Windows" else "-c"
    output = run_command(["ping", flag, "5", PING_HOST], timeout=18)
    latency = packet_loss = None
    m = re.search(r"Average\s*=\s*([\d.]+)\s*ms", output, re.I)
    if not m: m = re.search(r"=\s*[\d.]+/([\d.]+)/", output)
    if m:
        try: latency = float(m.group(1))
        except ValueError: pass
    m = re.search(r"\((\d+(?:\.\d+)?)%\s*loss\)", output, re.I)
    if not m: m = re.search(r"(\d+(?:\.\d+)?)%\s*packet loss", output, re.I)
    if m:
        try: packet_loss = float(m.group(1))
        except ValueError: pass
    return latency, packet_loss


def calculate_score(signal, latency, packet_loss):
    if signal is None and latency is None and packet_loss is None:
        return None   # nothing measured, so no score
    score = 100
    if signal is not None:
        if signal < 40: score -= 30
        elif signal < 65: score -= 15
        elif signal < 80: score -= 5
    if latency is not None:
        if latency > 150: score -= 25
        elif latency > 80: score -= 15
        elif latency > 40: score -= 5
    if packet_loss is not None: score -= min(30, round(packet_loss * 1.5))
    return max(0, min(100, score))


def get_recommendations(signal, latency, packet_loss):
    tips = []
    if signal is not None and signal < 65:
        tips.append("Move closer to the router or reduce walls and obstacles between your device and the router.")
    if latency is not None and latency > 80:
        tips.append("High latency detected. Pause large downloads and check whether several devices are using the connection.")
    if packet_loss is not None and packet_loss > 0:
        tips.append("Packet loss detected. Check Wi-Fi interference, router placement, and whether the connection is stable.")
    if signal is None and latency is None and packet_loss is None:
        tips.append("No measurements available. Check that Wi-Fi is on, the WLAN service is running, and you are online.")
    elif not tips:
        tips.append("The measured connection looks stable. Continue monitoring at different times and locations.")
    return tips


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, recorded_at TEXT NOT NULL,
            signal INTEGER, latency REAL, packet_loss REAL, score INTEGER)""")


@app.get("/")
def home():
    return render_template("index.html", local_mode=True)

@app.get("/health")
def health():
    return jsonify({"ok": True, "agent": "Smart WiFi local dashboard", "version": "2.0"})

@app.get("/api/metrics")
def metrics():
    if not measure_lock.acquire(timeout=30):
        return jsonify({"message": "Another measurement is still running."}), 429
    try:
        return _metrics()
    finally:
        measure_lock.release()


def _metrics():
    wifi = get_wifi_details()
    latency, packet_loss = measure_connection()
    score = calculate_score(wifi["signal"], latency, packet_loss)
    recorded_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("INSERT INTO history (recorded_at, signal, latency, packet_loss, score) VALUES (?, ?, ?, ?, ?)",
                     (recorded_at, wifi["signal"], latency, packet_loss, score))
        conn.execute("DELETE FROM history WHERE id NOT IN (SELECT id FROM history ORDER BY id DESC LIMIT 20)")
    return jsonify({"ssid": wifi["ssid"], "signal": wifi["signal"], "channel": wifi["channel"],
                    "local_ip": get_local_ip(), "latency": latency, "packet_loss": packet_loss,
                    "score": score, "recommendations": get_recommendations(wifi["signal"], latency, packet_loss),
                    "recorded_at": recorded_at})

@app.get("/api/history")
def history():
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT recorded_at, signal, latency, packet_loss, score FROM history ORDER BY id DESC LIMIT 20").fetchall()
    rows.reverse()
    return jsonify([{"time": r[0], "signal": r[1], "latency": r[2], "packet_loss": r[3], "score": r[4]} for r in rows])

def http_speed_test():
    """Dependency-free fallback using Cloudflare's public speed endpoints."""
    headers = {"User-Agent": "Mozilla/5.0 SmartWiFiAnalyzer"}
    start = time.time()
    got = 0
    req = urllib.request.Request("https://speed.cloudflare.com/__down?bytes=20000000", headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            got += len(chunk)
    download = round(got * 8 / max(time.time() - start, 0.001) / 1_000_000, 2)

    payload = bytes(6_000_000)
    start = time.time()
    req = urllib.request.Request("https://speed.cloudflare.com/__up", data=payload, method="POST",
                                 headers={**headers, "Content-Type": "application/octet-stream"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()
    upload = round(len(payload) * 8 / max(time.time() - start, 0.001) / 1_000_000, 2)
    return download, upload


@app.post("/api/speedtest")
def run_speedtest():
    errors = []
    try:
        import speedtest as speedtest_lib
        tester = speedtest_lib.Speedtest()
        tester.get_best_server()
        download = round(tester.download() / 1_000_000, 2)
        upload = round(tester.upload() / 1_000_000, 2)
        return jsonify({"success": True, "download": download, "upload": upload})
    except Exception as exc:
        errors.append(str(exc))
    try:
        download, upload = http_speed_test()
        return jsonify({"success": True, "download": download, "upload": upload,
                        "note": "Speed test completed (approximate, fallback method)."})
    except Exception as exc:
        errors.append(str(exc))
    return jsonify({"success": False, "message": "Speed test failed. Check the internet connection and try again.",
                    "detail": " | ".join(errors)}), 500


init_db()   # make sure the table exists no matter how the app is started

if __name__ == "__main__":
    print("\nSmart WiFi Analyzer is ready: http://127.0.0.1:8765")
    print("Keep this window open while using the dashboard. Press Ctrl+C to stop.\n")
    app.run(host="127.0.0.1", port=8765, debug=False, threaded=True)

from flask import Flask, render_template, send_from_directory, abort
from pathlib import Path

BASE = Path(__file__).resolve().parent
app = Flask(__name__, template_folder="templates", static_folder="static")


@app.get("/")
def home():
    return render_template("index.html", local_mode=False)


@app.get("/download-agent")
def download_agent():
    if not (BASE / "static" / "windows-agent.zip").exists():
        abort(404, description="windows-agent.zip is missing from the static folder.")
    return send_from_directory(BASE / "static", "windows-agent.zip", as_attachment=True,
                               download_name="Smart-WiFi-Windows-App.zip")


@app.get("/health")
def health():
    return {"ok": True, "service": "Smart WiFi public website"}

# Smart WiFi Performance Analyzer

## Architecture
- **Render** hosts a public preview page (sample data) and the Windows-app download.
- The **Windows app** (`start_agent.bat`) serves the real dashboard at http://127.0.0.1:8765 and measures
  Wi-Fi signal, channel, latency, packet loss and speed on the user's own PC.
  (A cloud server cannot see a visitor's Wi-Fi, so live measurement only works locally.)

## Repo layout
```
web_app.py  requirements.txt  render.yaml  README.md
templates/index.html
static/style.css  static/app.js  static/windows-agent.zip
```
The local app files (`local_app.py`, `requirements-agent.txt`, `start_agent.bat`) sit in the repo root.
After changing any of them, or the templates/static files, rebuild the ZIP: `python build_agent_zip.py`.

## Deploy
Push to GitHub; Render builds from `render.yaml` and health-checks `/health`.

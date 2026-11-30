"""Rebuild static/windows-agent.zip from the local app files. Run: python build_agent_zip.py"""
import zipfile
from pathlib import Path
base = Path(__file__).resolve().parent
files = ["local_app.py", "requirements-agent.txt", "start_agent.bat",
         "templates/index.html", "static/style.css", "static/app.js"]
out = base / "static" / "windows-agent.zip"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(base / f, f)
print("Built", out)

"""Open a site in the browser: python open_site.py sites/SITE_FOLDER [PORT]

The site was written by AI, so it runs in Docker and can only touch its own data folder.
Stop it with Ctrl-C.

If the site needs settings, such as an owner's login, put them in SITE_FOLDER/site.env, one NAME=value per line.
"""
import os
import subprocess
import sys
from pathlib import Path

import referee
from run import SITES

if len(sys.argv) not in (2, 3):
    sys.exit(__doc__)
site = Path(sys.argv[1]).resolve()
port = sys.argv[2] if len(sys.argv) == 3 else "8000"
if not (site / "app/main.py").is_file():
    sys.exit(f"There is no site in {site}")
try:
    image = referee.prepare()
except referee.DockerProblem as problem:
    sys.exit(str(problem))
files = [file for file in (SITES / "google.env", site / "site.env") if file.is_file()]  # all sites share Google's keys
settings = [part for file in files for part in ("--env-file", str(file))]
data = site / "data"
data.mkdir(exist_ok=True)
print(f"Open http://localhost:{port} (Ctrl-C stops it)", flush=True)
start = "import uvicorn; from app.main import create_app; uvicorn.run(create_app('/data/site.db'), host='0.0.0.0', port=8000)"
try:
    code = subprocess.call(
        ["docker", "run", "--rm", "--init", "--publish", f"127.0.0.1:{port}:8000", "--memory", "512m", "--cpus", "1",
         "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
         "--user", f"{os.getuid()}:{os.getgid()}", "--volume", f"{site / 'app'}:/work/app:ro",
         "--volume", f"{data}:/data", *settings, image, "python", "-c", start]
    )  # fmt: skip
except KeyboardInterrupt:
    code = 0
sys.exit(code)

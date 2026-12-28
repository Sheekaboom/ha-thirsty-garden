"""Install the newest Home Assistant and what its basic parts need."""

import json
from pathlib import Path
import subprocess
import sys

# Set up by Home Assistant itself on first start; their dependencies follow.
USED = ("config", "default_config", "frontend", "google_translate", "met", "onboarding", "radio_browser", "recorder", "template")


def pip(*names: str) -> None:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", *names])


pip("homeassistant")
import homeassistant  # noqa: E402

folder = Path(homeassistant.__file__).parent / "components"
seen, todo, needs = set(), list(USED), set()
while todo:
    name = todo.pop()
    file = folder / name / "manifest.json"
    if name in seen or not file.exists():
        continue
    seen.add(name)
    manifest = json.loads(file.read_text())
    needs.update(manifest.get("requirements", []))
    todo += manifest.get("dependencies", [])
# Imported by Home Assistant's own parts without being declared as dependencies
for name in ("ai_task", "camera", "conversation", "ffmpeg", "infrared", "radio_frequency", "stream", "tts"):
    file = folder / name / "manifest.json"
    if file.exists():
        needs.update(json.loads(file.read_text()).get("requirements", []))
pip(*sorted(needs))

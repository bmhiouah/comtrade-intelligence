"""Install per-user macOS collection schedules. Run from the project's Python environment."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
AGENTS = Path.home() / "Library" / "LaunchAgents"


def install(kind, schedule):
    name = f"org.comtrade-intelligence.{kind}"
    location = AGENTS / (name + ".plist")
    job = {
        "Label": name,
        "WorkingDirectory": str(ROOT),
        "ProgramArguments": [sys.executable, "-m", "comtrade_intelligence.refresh", kind],
        "EnvironmentVariables": {"PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
        "StandardOutPath": str(ROOT / "data" / f"{kind}-refresh.log"),
        "StandardErrorPath": str(ROOT / "data" / f"{kind}-refresh.log"),
        **schedule,
    }
    data = plistlib.dumps(job)
    if location.exists() and location.read_bytes() != data:
        raise RuntimeError(f"Existing schedule differs at {location}")
    location.write_bytes(data)
    domain = f"gui/{os.getuid()}"
    loaded = subprocess.run(["launchctl", "print", f"{domain}/{name}"], capture_output=True)
    if loaded.returncode:
        subprocess.run(["launchctl", "bootstrap", domain, str(location)], check=True)
    print(f"Installed {name}")


if __name__ == "__main__":
    AGENTS.mkdir(exist_ok=True)
    install("italy", {"StartCalendarInterval": {"Minute": 20}})
    install("trade", {"StartCalendarInterval": {"Hour": 7, "Minute": 35}})

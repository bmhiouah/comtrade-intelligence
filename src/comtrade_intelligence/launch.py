"""Launch the local read-only explorer without touching ingestion or credentials."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]


def explorer_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as r:
            p = json.load(r)
            return p.get("app") == "comtrade-intelligence" and p.get("status") == "ok"
    except (OSError, ValueError, urllib.error.URLError):
        return False


def launch(open_browser: bool = True) -> str:
    if not (PROJECT / "web/dist/index.html").is_file():
        raise RuntimeError("Interface absente : dans web/, exécuter npm ci puis npm run build")
    for port in range(8765, 8776):
        if explorer_running(port):
            url = f"http://127.0.0.1:{port}"
            if open_browser:
                webbrowser.open(url)
            return url
    port = None
    for candidate in range(8765, 8776):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", candidate))
                port = candidate
                break
            except OSError:
                pass
    if port is None:
        raise RuntimeError("Aucun port local disponible entre 8765 et 8775")
    directory = PROJECT / "data"
    directory.mkdir(exist_ok=True)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(PROJECT / "src")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    with (directory / "explorer.log").open("a", encoding="utf-8") as log:
        process = subprocess.Popen([sys.executable, "-m", "comtrade_intelligence", "serve", "--port", str(port)],
                                   cwd=PROJECT, env=env, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=log, start_new_session=True)
    for _ in range(100):
        if explorer_running(port):
            url = f"http://127.0.0.1:{port}"
            if open_browser:
                webbrowser.open(url)
            return url
        if process.poll() is not None:
            raise RuntimeError("Le serveur local n’a pas démarré ; consulter data/explorer.log")
        time.sleep(0.1)
    raise RuntimeError("Démarrage trop long ; consulter data/explorer.log")

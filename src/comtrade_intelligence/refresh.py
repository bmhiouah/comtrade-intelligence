"""Background refreshes for the desktop app, independent of browser requests."""

from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
import fcntl
import json
from pathlib import Path
import sqlite3
import sys

from .collector import energy_collect, publish
from .energy_plan import energy_scope_key, load_energy_config
from .coverage import scope_for_key
from .secrets import get_api_key
from .store import Store

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"


def refresh_trade():
    """Finish pending history first. Check recent releases weekly and older years monthly."""
    configs = [load_energy_config(ROOT / "configs" / f"energy_world_{pair}.toml")
               for pair in ("2022_2023", "2020_2021", "2024_2025")]
    now = datetime.now(UTC)
    for year in range(2026, now.year):
        configs.append(replace(configs[-1], name=f"energy-world-{year}", periods=(str(year),)))
    for config in configs:
        with closing(Store(config.database)) as store:
            scope = scope_for_key(store.db, energy_scope_key(config))
            if scope:
                row = store.db.execute("SELECT published_at FROM published_scopes WHERE scope_id=?",
                                       (scope,)).fetchone()
                if not row and publish(store.db, scope):
                    continue
                interval = 7 if int(config.periods[-1]) >= now.year - 3 else 30
                if row and datetime.fromisoformat(row[0]) > now - timedelta(days=interval):
                    continue
        result = energy_collect(config, get_api_key(ROOT))
        if not result["all_verified"]:
            raise RuntimeError("Annual collection paused. Resume from saved checkpoints.")
        print(config.name, result["current_rows"], flush=True)


def run(kind):
    with (DATA / f"{kind}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if kind == "italy":
            from .italy import collect
            collect(DATA / "italy.sqlite3")
        elif kind == "trade":
            refresh_trade()
        else:
            raise ValueError("Unknown collection")


if __name__ == "__main__":
    run(sys.argv[1])

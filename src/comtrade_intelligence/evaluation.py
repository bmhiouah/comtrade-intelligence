"""Prospective evaluation of a noon signal against the end-of-day physical gap."""

from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import sqlite3
from statistics import median

from .italy import FLOW, POINTS, ROME, gas_day


def totals(rows, cutoff, day, end_hour):
    """Use only revisions actually collected by the cutoff, with full point coverage."""
    observed = {}
    start = datetime(day.year, day.month, day.day, 6, tzinfo=ROME).astimezone(UTC)
    end = start + timedelta(hours=end_hour)
    for row in rows:
        if row["observed"] > cutoff or (row["updated"] and row["updated"] > cutoff):
            continue
        hour = datetime.fromisoformat(row["start"])
        if start <= hour < end:
            observed[row["point"], hour] = row["gwh"]
    if len(observed) != len(POINTS) * end_hour or None in observed.values():
        return None
    return sum(observed.values())


def evaluate(path):
    """At noon use the first five gas hours, allowing one hour for publication.

    Compare a persistence rule to the always-quiet baseline. A material event is
    a 5% shortfall of at least 10 GWh against the preceding 14 gas days.
    """
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""SELECT point,start,updated,observed,gwh FROM readings
            WHERE frequency='hour' AND indicator=? ORDER BY updated,observed,rowid""", (FLOW,))
        by_day = defaultdict(list)
        for row in rows:
            by_day[gas_day(row["start"])].append(row)
        first, last = db.execute("SELECT min(finished),max(finished) FROM runs WHERE error IS NULL").fetchone()
    counts = dict(eligible=0, missing=0, events=0, true_alerts=0, false_alerts=0, missed=0)
    if first and last:
        for day in sorted(by_day):
            cutoff = datetime(day.year, day.month, day.day, 12, tzinfo=ROME).astimezone(UTC)
            end = (cutoff + timedelta(hours=22)).isoformat()
            if cutoff.isoformat() < first or end > last:
                continue
            if (cutoff + timedelta(hours=18)).astimezone(ROME).hour != 6:
                counts["missing"] += 1
                continue
            previous = [by_day[day - timedelta(days=i)] for i in range(1, 15)]
            morning = [totals(group, cutoff.isoformat(), day - timedelta(days=i), 5)
                       for i, group in enumerate(previous, 1)]
            full = [totals(group, cutoff.isoformat(), day - timedelta(days=i), 24)
                    for i, group in enumerate(previous, 1)]
            early = totals(by_day[day], cutoff.isoformat(), day, 5)
            actual = totals(by_day[day], end, day, 24)
            if None in (early, actual) or None in morning or None in full:
                counts["missing"] += 1
                continue
            expected = median(full)
            event = expected - actual >= max(10, expected * .05)
            alert = median(morning) - early >= max(1, median(morning) * .05)
            counts["eligible"] += 1
            counts["events"] += int(event)
            counts["true_alerts"] += int(event and alert)
            counts["false_alerts"] += int(alert and not event)
            counts["missed"] += int(event and not alert)
    n = counts["eligible"]
    counts["false_alerts_per_week"] = 7 * counts["false_alerts"] / n if n else None
    counts["quiet_baseline_missed"] = counts["events"]
    counts["warning_hours"] = 18 if counts["true_alerts"] else None
    return counts


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[2] / "data/italy.sqlite3"
    print(json.dumps(evaluate(path), indent=2))

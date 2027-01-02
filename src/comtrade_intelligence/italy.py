"""Snam entry flows from ENTSOG. Each revision remains reproducible from its source response."""

from collections import defaultdict
from contextlib import closing
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import math
import sqlite3
from statistics import median
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

ROME = ZoneInfo("Europe/Rome")
POINTS = {"ITP-00008": "Melendugno", "ITP-00074": "Gela", "ITP-00093": "Mazara del Vallo"}
OPERATOR = "IT-TSO-0001"
API = "https://transparency.entsog.eu/api/v1/operationaldatas.json"
FLOW = "Physical Flow"
DAILY = (FLOW, "Nomination", "Renomination", "Planned interruption of firm capacity",
         "Unplanned interruption of firm capacity")
SCHEMA = """
CREATE TABLE IF NOT EXISTS responses(
    digest TEXT PRIMARY KEY, url TEXT NOT NULL, fetched TEXT NOT NULL, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS readings(
    point TEXT, indicator TEXT, frequency TEXT, start TEXT, end TEXT,
    updated TEXT, observed TEXT, status TEXT, unit TEXT, gwh REAL,
    digest TEXT REFERENCES responses(digest), revision TEXT UNIQUE);
CREATE INDEX IF NOT EXISTS by_period ON readings(frequency,start,point,indicator);
CREATE TABLE IF NOT EXISTS runs(started TEXT PRIMARY KEY, finished TEXT, error TEXT);
"""


def timestamp(raw):
    value = datetime.fromisoformat(raw)
    if value.tzinfo is None:
        raise ValueError("Timestamp lacks an offset")
    return value.astimezone(UTC).isoformat()


def gas_day(start):
    return (datetime.fromisoformat(start).astimezone(ROME) - timedelta(hours=6)).date()


def request_url(start, end, frequency):
    indicators = DAILY if frequency == "day" else (FLOW,)
    params = dict(pointDirection=",".join(f"{OPERATOR}{p}entry" for p in POINTS),
                  indicator=",".join(indicators), periodType=frequency, timeZone="UTC",
                  limit=5000, **{"from": start, "to": end})
    return API + "?" + urlencode(params, safe=",")


def download(url):
    for attempt in range(3):
        try:
            with urlopen(url, timeout=40) as response:
                return response.read()
        except (URLError, TimeoutError) as exc:
            if attempt == 2 or (isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504)):
                raise
            delay = int(exc.headers.get("Retry-After", 0)) if isinstance(exc, HTTPError) else 0
            time.sleep(max(delay, 3 * 2**attempt))


def archive(db, body, url, observed):
    document = json.loads(body)
    rows = document["operationaldatas"]
    meta = document["meta"]
    if not rows or len(rows) != meta["count"] or len(rows) >= meta["limit"] or meta["offset"]:
        raise ValueError("Empty, truncated or inconsistent ENTSOG response")
    frequency = meta["query"]["periodType"]
    unit = {"day": "kWh/d", "hour": "kWh/h"}[frequency]
    digest = sha256(body).hexdigest()
    values = []
    keys = set()
    for row in rows:
        point, indicator = row["pointKey"], row["indicator"]
        if (point not in POINTS or row["operatorKey"] != OPERATOR or row["directionKey"] != "entry"
                or row["unit"] != unit or row["periodType"] != frequency or indicator not in DAILY):
            raise ValueError("Unexpected point, measure or unit")
        start, end = timestamp(row["periodFrom"]), timestamp(row["periodTo"])
        key = (point, indicator, start)
        if key in keys or start >= end:
            raise ValueError("Duplicate or invalid interval")
        keys.add(key)
        if indicator in DAILY[:3]:
            duration = datetime.fromisoformat(end) - datetime.fromisoformat(start)
            if frequency == "hour" and duration != timedelta(hours=1):
                raise ValueError("Expected a one-hour interval")
            if frequency == "day" and (duration.total_seconds() not in (82800, 86400, 90000)
                    or any(datetime.fromisoformat(t).astimezone(ROME).hour != 6 for t in (start, end))):
                raise ValueError("Invalid gas day")
        value = None if row["isNA"] or row["value"] in (None, "") else float(row["value"]) / 1e6
        if value is not None and not math.isfinite(value):
            raise ValueError("Non-finite reading")
        updated = timestamp(row["lastUpdateDateTime"]) if row["lastUpdateDateTime"] else None
        revision = sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
        values.append((point, indicator, frequency, start, end, updated, observed,
                       row["flowStatus"], unit, value, digest, revision))
    with db:
        db.execute("INSERT OR IGNORE INTO responses VALUES (?,?,?,?)", (digest, url, observed, body))
        db.executemany("INSERT OR IGNORE INTO readings VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", values)


def collect(path, days=90):
    now = datetime.now(UTC)
    today = now.astimezone(ROME).date()
    with closing(sqlite3.connect(path, timeout=30)) as db:
        db.executescript(SCHEMA)
        db.execute("PRAGMA foreign_keys=ON")
        start = now.isoformat()
        with db:
            db.execute("INSERT INTO runs(started) VALUES (?)", (start,))
        error = None
        try:
            for frequency in ("day", "hour"):
                last = db.execute("SELECT max(start) FROM readings WHERE frequency=? AND indicator=?",
                                  (frequency, FLOW)).fetchone()[0]
                begin = today - timedelta(days=days)
                if last:
                    begin = min(today - timedelta(days=7), gas_day(last) - timedelta(days=1))
                while begin < today:
                    end = min(today + timedelta(days=1), begin + timedelta(days=14 if frequency == "hour" else 90))
                    url = request_url(begin, end, frequency)
                    body = download(url)
                    archive(db, body, url, datetime.now(UTC).isoformat())
                    begin = end
                    if begin < today:
                        time.sleep(2)
        except Exception as exc:
            error = type(exc).__name__
            raise
        finally:
            with db:
                db.execute("UPDATE runs SET finished=?,error=? WHERE started=?",
                           (datetime.now(UTC).isoformat(), error, start))


def latest(db):
    db.row_factory = sqlite3.Row
    return db.execute("""
        SELECT r.*, s.url FROM readings r JOIN responses s USING(digest)
        WHERE r.rowid IN (SELECT rowid FROM (
            SELECT rowid, row_number() OVER (
                PARTITION BY point,indicator,frequency,start
                ORDER BY updated DESC, observed DESC, rowid DESC) AS rank FROM readings
        ) WHERE rank=1) ORDER BY start
    """).fetchall()


def compare(points, minimum=10):
    """Aggregate only a complete panel. Positive offsets are capped at the drop."""
    if len(points) != len(POINTS) or any(p["actual"] is None or p["expected"] is None for p in points):
        return {"state": "Data delayed", "gap": None, "offset": None}
    deviations = [p["actual"] - p["expected"] for p in points]
    drop = sum(max(0, -v) for v in deviations)
    offset = min(drop, sum(max(0, v) for v in deviations))
    gap = drop - offset
    expected = sum(p["expected"] for p in points)
    state = "Within range"
    if drop >= minimum and gap < minimum / 10:
        state = "Change offset"
    elif gap >= minimum and expected > 0 and gap / expected >= .05:
        state = "Below baseline"
    return {"state": state, "gap": gap, "offset": offset, "drop": drop}


def flag_events(hours, stale):
    """Require consecutive completed hours. Gaps in publication break the sequence."""
    previous = None
    for hour in hours:
        state = hour["state"]
        if state == "Below baseline":
            hour["state"] = "Investigate" if previous == state else "Watch"
        elif state == "Within range" and previous == "Below baseline":
            hour["state"] = "Resolved"
        previous = state
    if hours and stale:
        hours[-1]["state"] = "Data delayed"


def monitor(path, now=None):
    now = now or datetime.now(UTC)
    if not path.exists():
        return {"days": [], "message": "Waiting for the first ENTSOG collection."}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        runs = db.execute("SELECT finished,error FROM runs ORDER BY started DESC LIMIT 1").fetchone()
        rows = latest(db)
    daily, hourly = defaultdict(dict), defaultdict(dict)
    interruptions = []
    for row in rows:
        if row["indicator"] not in DAILY[:3]:
            if row["gwh"] and row["frequency"] == "day":
                interruptions.append(dict(point=POINTS[row["point"]], start=row["start"], end=row["end"],
                                          type=row["indicator"], gwh=row["gwh"], source=row["url"]))
            continue
        if datetime.fromisoformat(row["end"]) > now:
            continue
        if row["frequency"] == "day":
            daily[gas_day(row["start"])][row["point"], row["indicator"]] = row
        else:
            hourly[row["start"]][row["point"]] = row
    days = []
    yesterday = gas_day(now.isoformat()) - timedelta(days=1)
    first = min(daily, default=yesterday)
    for offset in range((yesterday-first).days+1):
        day = first + timedelta(days=offset)
        items = daily[day]
        points = []
        for key, name in POINTS.items():
            actual = items.get((key, FLOW))
            plan = items.get((key, "Nomination"))
            revised = items.get((key, "Renomination"))
            points.append(dict(name=name, actual=actual["gwh"] if actual else None,
                               expected=plan["gwh"] if plan else None,
                               revised=revised["gwh"] if revised else None,
                               status=actual["status"] if actual else "Missing",
                               updated=actual["updated"] if actual else None,
                               planned_at=plan["updated"] if plan else None,
                               revised_at=revised["updated"] if revised else None,
                               observed=actual["observed"] if actual else None,
                               source=actual["url"] if actual else None))
        day_start = datetime(day.year, day.month, day.day, 6, tzinfo=ROME)
        day_end = day_start + timedelta(days=1)
        notices = [notice for notice in interruptions if datetime.fromisoformat(notice["start"]) < day_end
                   and datetime.fromisoformat(notice["end"]) > day_start]
        result = compare(points)
        if result["state"] == "Below baseline":
            result["state"] = "Below nomination"
        days.append(dict(day=str(day), points=points, notices=notices, **result))
    hours = []
    last = datetime.fromisoformat(max(hourly)) if hourly else None
    for index in range(47, -1, -1) if last else ():
        start = (last - timedelta(hours=index)).isoformat()
        data = hourly.get(start, {})
        local = datetime.fromisoformat(start).astimezone(ROME)
        points = []
        for key, name in POINTS.items():
            prior = []
            for age in range(1, 15):
                earlier = (local - timedelta(days=age)).astimezone(UTC).isoformat()
                row = hourly.get(earlier, {}).get(key)
                if row and row["gwh"] is not None:
                    prior.append(row["gwh"])
            current = data.get(key)
            points.append(dict(name=name, actual=current["gwh"] if current else None,
                               updated=current["updated"] if current else None,
                               source=current["url"] if current else None,
                               expected=median(prior) if len(prior) >= 7 else None))
        hours.append(dict(start=start, points=points, **compare(points, minimum=1)))
    stale = not hours or now - datetime.fromisoformat(hours[-1]["start"]) > timedelta(hours=3)
    flag_events(hours, stale or bool(runs and runs[1]))
    return dict(days=days, hours=hours, stale=stale, refreshed=runs[0] if runs else None,
                error=runs[1] if runs else None)

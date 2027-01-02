"""SQLite: immutable raw responses, historical versions and atomic partition snapshots."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from .client import ApiError, Response
from .normalize import canonical, digest

SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY CHECK(version = 1));
INSERT OR IGNORE INTO schema_version VALUES (1);
CREATE TABLE IF NOT EXISTS runs (
 id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
 mode TEXT NOT NULL, config_json TEXT NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS partitions (id TEXT PRIMARY KEY, mode TEXT NOT NULL, request_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS raw_responses (
 id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id),
 partition_id TEXT REFERENCES partitions(id), kind TEXT NOT NULL,
 url TEXT NOT NULL, fetched_at TEXT NOT NULL, http_status INTEGER NOT NULL,
 body_sha256 TEXT NOT NULL, body BLOB NOT NULL, state TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS checkpoints (
 partition_id TEXT PRIMARY KEY REFERENCES partitions(id), status TEXT NOT NULL,
 run_id TEXT NOT NULL REFERENCES runs(id), response_id INTEGER REFERENCES raw_responses(id),
 row_count INTEGER, updated_at TEXT NOT NULL, error_code TEXT
);
CREATE TABLE IF NOT EXISTS trade_versions (
 id INTEGER PRIMARY KEY, trade_key TEXT NOT NULL, record_hash TEXT NOT NULL,
 record_json TEXT NOT NULL, first_response_id INTEGER NOT NULL REFERENCES raw_responses(id),
 UNIQUE(trade_key, record_hash)
);
CREATE TABLE IF NOT EXISTS response_rows (
 response_id INTEGER NOT NULL REFERENCES raw_responses(id),
 version_id INTEGER NOT NULL REFERENCES trade_versions(id),
 PRIMARY KEY(response_id, version_id)
);
CREATE TABLE IF NOT EXISTS current_records (
 trade_key TEXT NOT NULL, partition_id TEXT NOT NULL REFERENCES partitions(id),
 version_id INTEGER NOT NULL REFERENCES trade_versions(id),
 response_id INTEGER NOT NULL REFERENCES raw_responses(id),
 PRIMARY KEY(trade_key,partition_id)
);
CREATE TABLE IF NOT EXISTS reference_snapshots (
 name TEXT NOT NULL, response_id INTEGER NOT NULL REFERENCES raw_responses(id),
 PRIMARY KEY(name, response_id)
);
CREATE TABLE IF NOT EXISTS run_references (
 run_id TEXT NOT NULL REFERENCES runs(id), name TEXT NOT NULL,
 response_id INTEGER NOT NULL REFERENCES raw_responses(id),
 PRIMARY KEY(run_id, name, response_id)
);
CREATE TABLE IF NOT EXISTS scopes (
 id TEXT PRIMARY KEY, scope_key TEXT NOT NULL, name TEXT NOT NULL,
 plan_json TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_scopes_key ON scopes(scope_key, updated_at);
CREATE TABLE IF NOT EXISTS scope_members (
 scope_id TEXT NOT NULL REFERENCES scopes(id),
 partition_id TEXT NOT NULL REFERENCES partitions(id),
 role TEXT NOT NULL CHECK(role IN ('detail', 'control')),
 PRIMARY KEY(scope_id, partition_id)
);
CREATE TABLE IF NOT EXISTS run_scopes (
 run_id TEXT NOT NULL REFERENCES runs(id), scope_id TEXT NOT NULL REFERENCES scopes(id),
 plan_json TEXT NOT NULL, registered_at TEXT NOT NULL,
 PRIMARY KEY(run_id, scope_id)
);
CREATE TABLE IF NOT EXISTS scope_source_checks (
 id INTEGER PRIMARY KEY, scope_id TEXT NOT NULL REFERENCES scopes(id),
 checked_at TEXT NOT NULL, verified INTEGER NOT NULL CHECK(verified IN (0,1)),
 evidence_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS partition_evidence (
 response_id INTEGER PRIMARY KEY REFERENCES raw_responses(id),
 partition_id TEXT NOT NULL REFERENCES partitions(id),
 count_response_id INTEGER REFERENCES raw_responses(id),
 expected_count INTEGER CHECK(expected_count >= 0),
 observed_count INTEGER NOT NULL CHECK(observed_count >= 0),
 state TEXT NOT NULL CHECK(state IN ('legacy_unverified', 'verified_nonempty', 'verified_empty'))
);
CREATE INDEX IF NOT EXISTS idx_evidence_partition ON partition_evidence(partition_id);
CREATE TABLE IF NOT EXISTS request_slots (id INTEGER PRIMARY KEY, reserved_at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS idx_slots_time ON request_slots(reserved_at);
CREATE INDEX IF NOT EXISTS idx_current_partition ON current_records(partition_id);
CREATE TABLE IF NOT EXISTS published_scopes (
 scope_id TEXT PRIMARY KEY REFERENCES scopes(id), published_at TEXT NOT NULL, summary TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS published_members (
 scope_id TEXT NOT NULL REFERENCES published_scopes(scope_id), partition_id TEXT NOT NULL,
 response_id INTEGER NOT NULL REFERENCES raw_responses(id), PRIMARY KEY(scope_id,partition_id)
);
CREATE VIEW IF NOT EXISTS current_trades AS
SELECT c.trade_key, c.partition_id, c.version_id, c.response_id,
 r.fetched_at, r.url AS source_url,
 json_extract(v.record_json, '$.access_mode') AS access_mode,
 json_extract(v.record_json, '$.typeCode') AS type_code,
 json_extract(v.record_json, '$.freqCode') AS frequency,
 json_extract(v.record_json, '$.period') AS period,
 json_extract(v.record_json, '$.classificationCode') AS classification,
 json_extract(v.record_json, '$.classificationSearchCode') AS classification_search,
 json_extract(v.record_json, '$.isOriginalClassification') AS is_original_classification,
 json_extract(v.record_json, '$.reporterCode') AS reporter_code,
 json_extract(v.record_json, '$.partnerCode') AS partner_code,
 json_extract(v.record_json, '$.partner2Code') AS partner2_code,
 json_extract(v.record_json, '$.flowCode') AS flow,
 json_extract(v.record_json, '$.cmdCode') AS product_code,
 json_extract(v.record_json, '$.customsCode') AS customs_code,
 json_extract(v.record_json, '$.motCode') AS transport_code,
 json_extract(v.record_json, '$.mosCode') AS supply_code,
 json_extract(v.record_json, '$.primaryValue') AS primary_value_usd,
 json_extract(v.record_json, '$.cifvalue') AS cif_value_usd,
 json_extract(v.record_json, '$.fobvalue') AS fob_value_usd,
 json_extract(v.record_json, '$.netWgt') AS net_weight_kg,
 json_extract(v.record_json, '$.grossWgt') AS gross_weight_kg,
 json_extract(v.record_json, '$.qty') AS quantity,
 json_extract(v.record_json, '$.qtyUnitCode') AS quantity_unit_code,
 json_extract(v.record_json, '$.qtyUnitAbbr') AS quantity_unit,
 json_extract(v.record_json, '$.altQty') AS alt_quantity,
 json_extract(v.record_json, '$.altQtyUnitCode') AS alt_quantity_unit_code,
 json_extract(v.record_json, '$.altQtyUnitAbbr') AS alt_quantity_unit,
 json_extract(v.record_json, '$.qty_missing_unit') AS quantity_missing_unit,
 json_extract(v.record_json, '$.alt_qty_missing_unit') AS alt_quantity_missing_unit,
 json_extract(v.record_json, '$.isQtyEstimated') AS quantity_estimated,
 json_extract(v.record_json, '$.isAltQtyEstimated') AS alt_quantity_estimated,
 json_extract(v.record_json, '$.isNetWgtEstimated') AS net_weight_estimated,
 json_extract(v.record_json, '$.isGrossWgtEstimated') AS gross_weight_estimated,
 json_extract(v.record_json, '$.isReported') AS is_reported,
 json_extract(v.record_json, '$.isAggregate') AS is_aggregate,
 v.record_json
FROM current_records c JOIN trade_versions v ON v.id=c.version_id
JOIN raw_responses r ON r.id=c.response_id;
CREATE VIEW IF NOT EXISTS published_trades AS
SELECT c.scope_id, v.trade_key, c.partition_id, v.id AS version_id, c.response_id,
 r.fetched_at, json_extract(v.record_json, '$.access_mode') AS access_mode,
 json_extract(v.record_json, '$.freqCode') AS frequency,
 json_extract(v.record_json, '$.period') AS period,
 json_extract(v.record_json, '$.classificationCode') AS classification,
 json_extract(v.record_json, '$.reporterCode') AS reporter_code,
 json_extract(v.record_json, '$.partnerCode') AS partner_code,
 json_extract(v.record_json, '$.flowCode') AS flow,
 json_extract(v.record_json, '$.cmdCode') AS product_code,
 json_extract(v.record_json, '$.primaryValue') AS primary_value_usd, v.record_json
FROM published_members c JOIN response_rows rr ON rr.response_id=c.response_id
JOIN trade_versions v ON v.id=rr.version_id JOIN raw_responses r ON r.id=c.response_id;
"""


def now() -> str:
    return datetime.now(UTC).isoformat()


def partition_selection(mode: str, path: str, params: dict) -> str:
    """Stable business selection; response URLs preserve retrieval options."""
    return canonical({"mode": mode, "path": path,
                      "params": {k: v for k, v in params.items()
                                 if k not in {"maxRecords", "includeDesc"}}})


def find_partition(db: sqlite3.Connection, mode: str, path: str, params: dict) -> str | None:
    """Resolve current and legacy identities without mutating a read-only DB."""
    identity = partition_selection(mode, path, params)
    matches = []
    # Check every matching selection, even when the modern ID exists: ambiguous
    # legacy snapshots must never be silently hidden by the fast-path identity.
    for pid, spec_json in db.execute("SELECT id,request_json FROM partitions WHERE mode=?", (mode,)):
        spec = json.loads(spec_json)
        if partition_selection(spec["mode"], spec["path"], spec["params"]) == identity:
            matches.append(pid)
    if len(matches) > 1:
        raise ApiError("Plusieurs anciennes partitions recouvrent la même sélection; préserver la base et réconcilier les archives avant reprise")
    return matches[0] if matches else None


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)
        if sum(row[5] > 0 for row in self.db.execute("PRAGMA table_info(current_records)")) == 1:
            self._migrate_ownership()

    def _migrate_ownership(self):
        """Preserve legacy samples separately from verified annual collections."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if sum(row[5] > 0 for row in self.db.execute("PRAGMA table_info(current_records)")) != 1:
                return
            self.db.execute("""CREATE TABLE current_records_new (
                trade_key TEXT NOT NULL, partition_id TEXT NOT NULL REFERENCES partitions(id),
                version_id INTEGER NOT NULL REFERENCES trade_versions(id),
                response_id INTEGER NOT NULL REFERENCES raw_responses(id),
                PRIMARY KEY(trade_key,partition_id))""")
            self.db.execute("INSERT INTO current_records_new SELECT * FROM current_records")
            view = self.db.execute("SELECT sql FROM sqlite_master WHERE name='current_trades'").fetchone()[0]
            self.db.execute("DROP VIEW current_trades")
            self.db.execute("DROP TABLE current_records")
            self.db.execute("ALTER TABLE current_records_new RENAME TO current_records")
            self.db.execute("CREATE INDEX idx_current_partition ON current_records(partition_id)")
            self.db.execute(view)

    def close(self) -> None:
        self.db.close()

    def start_run(self, mode: str, config: str) -> str:
        run_id = str(uuid.uuid4())
        with self.db:
            self.db.execute("INSERT INTO runs VALUES (?, ?, NULL, ?, ?, 'running')",
                            (run_id, now(), mode, config))
        return run_id

    def finish_run(self, run_id: str, status: str) -> None:
        with self.db:
            self.db.execute("UPDATE runs SET finished_at=?,status=? WHERE id=?", (now(), status, run_id))

    def partition(self, mode: str, path: str, params: dict) -> str:
        spec = {"mode": mode, "path": path, "params": params}
        existing = self.find_partition(mode, path, params)
        if existing is not None:
            return existing
        pid = digest(partition_selection(mode, path, params))
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO partitions VALUES (?, ?, ?)", (pid, mode, canonical(spec)))
        return pid

    def find_partition(self, mode: str, path: str, params: dict) -> str | None:
        return find_partition(self.db, mode, path, params)

    def completed(self, pid: str, require_verified: bool = False) -> bool:
        if require_verified:
            from .coverage import partition_coverage
            return partition_coverage(self.db, pid)["state"] in {"verified_nonempty", "verified_empty"}
        row = self.db.execute("SELECT status FROM checkpoints WHERE partition_id=?", (pid,)).fetchone()
        return row is not None and row[0] == "complete"

    def register_scope(self, scope_key: str, scope_name: str, plan: dict,
                       members: list[tuple[str, str]], run_id: str) -> str:
        if not isinstance(scope_key, str) or not scope_key or not isinstance(scope_name, str) or not scope_name:
            raise ValueError("Identifiant et nom de périmètre requis")
        if any(role not in {"detail", "control"} for _, role in members):
            raise ValueError("Rôle de partition invalide")
        if len({pid for pid, _ in members}) != len(members):
            raise ValueError("Partition en double dans le périmètre")
        selected = sorted(members)
        scope_id = digest(canonical({"scope_key": scope_key, "members": selected}))
        plan_json, timestamp = canonical(plan), now()
        with self.db:
            self.db.execute("""INSERT INTO scopes VALUES (?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name,
                    plan_json=excluded.plan_json,updated_at=excluded.updated_at""",
                            (scope_id, scope_key, scope_name, plan_json, timestamp, timestamp))
            self.db.executemany("INSERT OR IGNORE INTO scope_members VALUES (?,?,?)",
                                [(scope_id, pid, role) for pid, role in selected])
            self.db.execute("INSERT OR REPLACE INTO run_scopes VALUES (?,?,?,?)",
                            (run_id, scope_id, plan_json, timestamp))
        return scope_id

    def set_scope_source_check(self, scope_id: str, verified: bool, evidence: dict) -> None:
        """Archive a source-revision check and update current scope evidence."""
        if type(verified) is not bool or not isinstance(evidence, dict):
            raise ValueError("Preuve de stabilité de source invalide")
        row = self.db.execute("SELECT plan_json FROM scopes WHERE id=?", (scope_id,)).fetchone()
        if row is None:
            raise ValueError("Périmètre inconnu")
        timestamp = now()
        plan = json.loads(row[0]) | {"source_revision_verified": verified,
                                  "source_check_evidence": evidence,
                                  "source_checked_at": timestamp}
        with self.db:
            self.db.execute("INSERT INTO scope_source_checks(scope_id,checked_at,verified,evidence_json) VALUES (?,?,?,?)",
                            (scope_id, timestamp, int(verified), canonical(evidence)))
            # updated_at identifies the most recently registered scope version.
            # A late source check on an older version must not supersede it.
            self.db.execute("UPDATE scopes SET plan_json=? WHERE id=?", (canonical(plan), scope_id))

    def reserve_request(self, interval: float, budget: int) -> float:
        current = time.time()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            last = self.db.execute("SELECT max(reserved_at) FROM request_slots").fetchone()[0]
            reserved = max(current, (last or 0) + interval)
            day = datetime.fromtimestamp(reserved, UTC).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
            count = self.db.execute("SELECT count(*) FROM request_slots WHERE reserved_at>=? AND reserved_at<?",
                                    (day, day + 86400)).fetchone()[0]
            if count >= budget:
                raise ApiError("Budget quotidien local atteint; reprendre demain ou revoir le périmètre")
            self.db.execute("INSERT INTO request_slots(reserved_at) VALUES (?)", (reserved,))
        return max(0.0, reserved - current)

    def raw(self, run_id: str, response: Response, kind: str, pid: str | None = None) -> int:
        with self.db:
            cur = self.db.execute("""INSERT INTO raw_responses
                (run_id,partition_id,kind,url,fetched_at,http_status,body_sha256,body)
                VALUES (?,?,?,?,?,?,?,?)""", (run_id, pid, kind, response.url, response.fetched_at,
                                               response.status, digest(response.body), response.body))
        return cur.lastrowid

    def checkpoint(self, pid: str, run_id: str, status: str, response_id: int | None = None,
                   count: int | None = None, error: str | None = None) -> None:
        self.db.execute("INSERT OR REPLACE INTO checkpoints VALUES (?,?,?,?,?,?,?)",
                        (pid, status, run_id, response_id, count, now(), error))

    def apply(self, pid: str, run_id: str, response_id: int, records: list[dict],
              evidence: dict | None = None) -> None:
        expected, observed, count_id, state = None, len(records), None, "legacy_unverified"
        if evidence is not None:
            expected, observed = evidence.get("expected_count"), evidence.get("observed_count")
            count_id, state = evidence.get("count_response_id"), evidence.get("state")
            if (type(expected) is not int or type(observed) is not int or expected < 0
                    or expected != observed or observed != len(records)
                    or state != ("verified_nonempty" if observed else "verified_empty")
                    or type(count_id) is not int or count_id == response_id):
                raise ValueError("Preuve de comptage incohérente")
        # All inserts, removals, response state and the completion checkpoint share
        # one transaction. Even a validated empty response replaces the old snapshot.
        with self.db:
            if evidence is not None:
                for rid, kind in ((response_id, "trade"), (count_id, "count")):
                    source = self.db.execute("SELECT run_id,partition_id,kind,state FROM raw_responses WHERE id=?", (rid,)).fetchone()
                    if (source is None or tuple(source[:3]) != (run_id, pid, kind)
                            or source[3] == "rejected"):
                        raise ValueError("Provenance de réponse incompatible avec la preuve de comptage")
            self.db.execute("DELETE FROM current_records WHERE partition_id=?", (pid,))
            annual = self.db.execute("""SELECT 1 FROM run_scopes r JOIN scope_members m USING(scope_id)
                WHERE r.run_id=? AND m.partition_id=? AND json_extract(r.plan_json,'$.scope_kind')='energy_global'""",
                (run_id, pid)).fetchone()
            for r in records:
                owners = self.db.execute("""SELECT c.partition_id, json_extract(v.record_json,'$.record_role')
                    FROM current_records c JOIN trade_versions v ON v.id=c.version_id
                    WHERE c.trade_key=?""", (r["trade_key"],)).fetchall()
                if owners and (not annual or any(owner[1] is not None for owner in owners)):
                    raise sqlite3.IntegrityError("Overlapping trade selectors")
                self.db.execute("""INSERT OR IGNORE INTO trade_versions
                   (trade_key,record_hash,record_json,first_response_id) VALUES (?,?,?,?)""",
                                (r["trade_key"], r["record_hash"], canonical(r), response_id))
                vid = self.db.execute("SELECT id FROM trade_versions WHERE trade_key=? AND record_hash=?",
                                      (r["trade_key"], r["record_hash"])).fetchone()[0]
                # The only allowed overlap is an archived sample and an annual source.
                self.db.execute("INSERT INTO current_records VALUES (?,?,?,?)",
                                (r["trade_key"], pid, vid, response_id))
                self.db.execute("INSERT INTO response_rows VALUES (?,?)", (response_id, vid))
            self.db.execute("UPDATE raw_responses SET state='accepted' WHERE id=?", (response_id,))
            if count_id is not None:
                self.db.execute("UPDATE raw_responses SET state='accepted' WHERE id=?", (count_id,))
            self.db.execute("INSERT INTO partition_evidence VALUES (?,?,?,?,?,?)",
                            (response_id, pid, count_id, expected, observed, state))
            self.checkpoint(pid, run_id, "complete", response_id, len(records))

    def failed(self, pid: str, run_id: str, error: str, response_id: int | None) -> None:
        with self.db:
            if response_id:
                self.db.execute("UPDATE raw_responses SET state='rejected' WHERE id=?", (response_id,))
            self.checkpoint(pid, run_id, "failed", response_id, error=error)

    def reference(self, name: str, run_id: str, response: Response) -> dict:
        rid = self.raw(run_id, response, "reference")
        try:
            p = json.loads(response.body)
            if not isinstance(p, dict) or not isinstance(p.get("results"), list):
                raise ValueError
            if p.get("more"):
                raise ValueError
        except (ValueError, UnicodeError):
            with self.db:
                self.db.execute("UPDATE raw_responses SET state='rejected' WHERE id=?", (rid,))
            raise ApiError(f"Référentiel {name} invalide ou incomplet") from None
        with self.db:
            self.db.execute("INSERT INTO reference_snapshots VALUES (?,?)", (name, rid))
            self.db.execute("UPDATE raw_responses SET state='accepted' WHERE id=?", (rid,))
        return p

    def cached_reference(self, name: str) -> dict | None:
        cached = self.cached_reference_with_id(name)
        return cached[0] if cached else None

    def cached_reference_with_id(self, name: str) -> tuple[dict, int] | None:
        row = self.db.execute("""SELECT r.body,r.id FROM reference_snapshots s
           JOIN raw_responses r ON r.id=s.response_id WHERE s.name=?
           AND r.state='accepted' AND r.kind='reference' ORDER BY r.id DESC LIMIT 1""", (name,)).fetchone()
        return (json.loads(row[0]), row[1]) if row else None

    def link_reference_usage(self, run_id: str, name: str, response_id: int) -> None:
        if self.db.execute("""SELECT 1 FROM reference_snapshots s JOIN raw_responses r ON r.id=s.response_id
                           WHERE s.name=? AND s.response_id=? AND r.state='accepted' AND r.kind='reference'""",
                           (name, response_id)).fetchone() is None:
            raise ValueError("Snapshot de référentiel inconnu")
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO run_references VALUES (?,?,?)", (run_id, name, response_id))

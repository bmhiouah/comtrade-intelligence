"""Read-only coverage reports for explicitly registered dataset selections.

No function expands a scope to all records in a database. A verified empty
response is a successful count reconciliation, not a claim of zero trade or an
unpublished source dataset.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from contextlib import contextmanager
from typing import Iterator

STATES = ("not_collected", "failed", "running", "legacy_unverified",
          "verified_nonempty", "verified_empty")
VERIFIED = {"verified_nonempty", "verified_empty"}


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


@contextmanager
def read_snapshot(db: sqlite3.Connection) -> Iterator[None]:
    """Keep report and optional export reads on one consistent SQLite snapshot.

    An existing caller transaction remains owned by that caller. This context
    itself never commits writes; it only releases a read transaction it started.
    """
    owned = not db.in_transaction
    if owned:
        db.execute("BEGIN")
    try:
        yield
    finally:
        if owned:
            db.rollback()


def scope_for_key(db: sqlite3.Connection, key: str) -> str | None:
    """Return the latest registered version of a scope, without creating it."""
    if not _has_table(db, "scopes"):
        return None
    row = db.execute("SELECT id FROM scopes WHERE scope_key=? ORDER BY updated_at DESC,id DESC LIMIT 1", (key,)).fetchone()
    return row[0] if row else None


def partition_coverage(db: sqlite3.Connection, partition_id: str) -> dict:
    """Inspect latest attempt and its matching evidence, never older success."""
    with read_snapshot(db):
        return _partition_coverage(db, partition_id)


def _partition_coverage(db: sqlite3.Connection, partition_id: str) -> dict:
    row = db.execute("SELECT status,response_id,row_count,updated_at,error_code,run_id FROM checkpoints WHERE partition_id=?",
                     (partition_id,)).fetchone()
    current_rows = db.execute("SELECT count(*) FROM current_records WHERE partition_id=?", (partition_id,)).fetchone()[0]
    result = {"partition_id": partition_id, "state": "not_collected",
              "response_id": None, "count_response_id": None,
              "expected_count": None, "observed_count": None,
              "current_rows": current_rows, "updated_at": None, "error_code": None}
    if row is None:
        return result
    status, response_id, count, updated, error, checkpoint_run = row
    result.update(response_id=response_id, updated_at=updated, error_code=error)
    if status != "complete":
        result["state"] = status if status in {"running", "failed"} else "failed"
        return result
    result.update(state="legacy_unverified", observed_count=count)
    if not _has_table(db, "partition_evidence"):
        return result
    proof = db.execute("""SELECT e.partition_id,e.count_response_id,e.expected_count,
        e.observed_count,e.state,t.state,c.state,t.partition_id,c.partition_id,
        t.kind,c.kind,t.run_id,c.run_id
        FROM partition_evidence e
        JOIN raw_responses t ON t.id=e.response_id
        LEFT JOIN raw_responses c ON c.id=e.count_response_id
        WHERE e.response_id=?""", (response_id,)).fetchone()
    if proof is None:
        return result
    (evidence_pid, count_id, expected, observed, state, raw_state, count_state,
     trade_pid, count_pid, trade_kind, count_kind, trade_run, count_run) = proof
    result.update(count_response_id=count_id, expected_count=expected, observed_count=observed)
    matching_rows = db.execute("SELECT count(*) FROM current_records WHERE partition_id=? AND response_id=?",
                               (partition_id, response_id)).fetchone()[0]
    if (state in VERIFIED and evidence_pid == partition_id
            and expected == observed == count == current_rows == matching_rows
            and raw_state == "accepted" and count_state == "accepted"
            and trade_pid == count_pid == partition_id and count_id != response_id
            and trade_kind == "trade" and count_kind == "count"
            and trade_run == count_run == checkpoint_run
            and state == ("verified_nonempty" if observed else "verified_empty")):
        result["state"] = state
    return result


def report_scope(db: sqlite3.Connection, scope_id: str) -> dict:
    """Describe current coverage, retaining unknown counts as NULL/None."""
    with read_snapshot(db):
        return _report_scope(db, scope_id)


def _report_scope(db: sqlite3.Connection, scope_id: str) -> dict:
    if not _has_table(db, "scopes"):
        raise ValueError("Périmètre non enregistré dans cette base")
    scope = db.execute("SELECT scope_key,name,plan_json FROM scopes WHERE id=?", (scope_id,)).fetchone()
    if scope is None:
        raise ValueError("Périmètre inconnu")
    key, name, plan_json = scope
    plan = json.loads(plan_json)
    members = list(db.execute("SELECT partition_id,role FROM scope_members WHERE scope_id=? ORDER BY role,partition_id", (scope_id,)))
    partitions = [_partition_coverage(db, pid) | {"role": role} for pid, role in members]
    counts = {state: 0 for state in STATES}
    role_counts = {role: {state: 0 for state in STATES} for role in ("detail", "control")}
    for entry in partitions:
        counts[entry["state"]] += 1
        role_counts[entry["role"]][entry["state"]] += 1
    expected = [p["expected_count"] for p in partitions]
    observed = [p["observed_count"] for p in partitions]
    dataset_coverage = plan.get("dataset_coverage", [])
    # The planner owns availability semantics. Never infer not_published from an
    # empty trade response; retain only its explicit, sourced declaration.
    source_gaps = sum(entry.get("state") == "no_dataset_available" for entry in dataset_coverage)
    unknown_source = 0
    selections = [(json.loads(spec)["params"], role) for spec, role in db.execute(
        """SELECT p.request_json,m.role FROM scope_members m
           JOIN partitions p ON p.id=m.partition_id WHERE m.scope_id=?""", (scope_id,))]
    missing_plan_datasets = []
    for entry in dataset_coverage:
        response_id = entry.get("availability_response_id")
        archived = db.execute("SELECT state FROM raw_responses WHERE id=?", (response_id,)).fetchone()
        if (entry.get("state") not in {"available", "no_dataset_available"}
                or archived is None or archived[0] != "accepted"):
            unknown_source += 1
        if entry.get("state") == "available":
            required_roles = entry.get("required_roles", plan.get("required_roles", ["detail"]))
            reporter = entry.get("reporter", entry.get("reporter_code"))
            present = {role for params, role in selections
                       if str(reporter) in str(params.get("reporterCode", "")).split(",")
                       and str(params.get("period")) == str(entry.get("period"))}
            missing_roles = sorted(set(required_roles) - present)
            if not required_roles or not set(required_roles) <= {"detail", "control"}:
                missing_roles = ["invalid_required_roles"]
            if missing_roles:
                missing_plan_datasets.append({"reporter": reporter,
                                              "period": entry.get("period"),
                                              "missing_roles": missing_roles})
    source_revision_verified = plan.get("source_revision_verified") is True
    requires_source_check = plan.get("requires_source_check") is True
    all_verified = (bool(partitions or dataset_coverage)
                    and all(p["state"] in VERIFIED for p in partitions)
                    and (bool(partitions) or not any(entry.get("state") == "available" for entry in dataset_coverage))
                    and not unknown_source
                    and not missing_plan_datasets
                    and (not requires_source_check or source_revision_verified))
    return {"scope_id": scope_id, "scope_key": key, "name": name, "plan": plan,
            "partitions": partitions, "partition_count": len(partitions),
            "counts": counts, "role_counts": role_counts,
            "dataset_coverage": dataset_coverage,
            "dataset_states": dict(Counter(entry.get("state", "unknown") for entry in dataset_coverage)),
            "source_gap_count": source_gaps,
            "all_source_available": not source_gaps and not unknown_source,
            "unknown_source_count": unknown_source,
            "missing_plan_dataset_count": len(missing_plan_datasets),
            "missing_plan_datasets": missing_plan_datasets,
            "requires_source_check": requires_source_check,
            "source_revision_verified": source_revision_verified,
            "expected_rows": sum(expected) if all(v is not None for v in expected) else None,
            "observed_rows": sum(observed) if all(v is not None for v in observed) else None,
            "known_expected_rows": sum(v for v in expected if v is not None),
            "known_observed_rows": sum(v for v in observed if v is not None),
            "current_rows": sum(p["current_rows"] for p in partitions),
            "all_verified": all_verified}


def scope_record_ids(db: sqlite3.Connection, scope_id: str, role: str = "detail") -> list[str]:
    """Return verified member partition IDs for a single explicit export role.

    The caller must also require report_scope(...)["all_verified"] for a complete
    export. This helper alone intentionally permits an explicitly partial export.
    """
    if role not in {"detail", "control"}:
        raise ValueError("Rôle de périmètre invalide")
    report = report_scope(db, scope_id)
    return [p["partition_id"] for p in report["partitions"]
            if p["role"] == role and p["state"] in VERIFIED]

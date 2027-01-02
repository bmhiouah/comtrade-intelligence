"""Resumable worldwide energy collection using the same verified ingestion engine."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from pathlib import Path

from .client import ApiError, AuthenticationError, Client
from .coverage import report_scope, scope_for_key
from .normalize import canonical
from .pipeline import References, collect_partition
from .store import Store, now

log = logging.getLogger(__name__)


def _datasets(plan: dict) -> dict:
    return {(str(x["period"]), int(x["reporterCode"])):
            (x.get("classificationCode"), x.get("datasetChecksum"), x.get("lastReleased"))
            for snapshot in plan.get("availability_snapshots", [])
            for x in snapshot.get("datasets", [])}


def publish(db, scope_id):
    """Pin immutable response IDs only after the complete scope passes verification."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        report = report_scope(db, scope_id)
        if not report["all_verified"]:
            return False
        summary = {k: v for k, v in report.items() if k not in ("partitions", "dataset_coverage", "plan")}
        summary["periods"] = report["plan"]["periods"]
        summary["source_versions"] = [[period, code, version]
                                      for (period, code), version in _datasets(report["plan"]).items()]
        summary["annual"] = {}
        for period in summary["periods"]:
            entries = [entry for entry in report["dataset_coverage"] if str(entry["period"]) == period]
            summary["annual"][period] = {
                "available": sum(entry["state"] == "available" for entry in entries),
                "unavailable": sum(entry["state"] == "no_dataset_available" for entry in entries),
                "revisions": sorted({entry["classification"] for entry in entries if entry["classification"]}),
            }
        summary["controls"] = reconcile_chapter(db, scope_id).get("groups", {})
        summary["published_at"] = now()
        db.execute("""INSERT INTO published_scopes VALUES (?,?,?)
            ON CONFLICT(scope_id) DO UPDATE SET published_at=excluded.published_at,summary=excluded.summary""",
                   (scope_id, summary["published_at"], canonical(summary)))
        db.execute("DELETE FROM published_members WHERE scope_id=?", (scope_id,))
        db.executemany("INSERT INTO published_members VALUES (?,?,?)",
                       [(scope_id, p["partition_id"], p["response_id"]) for p in report["partitions"]])
        return True


def energy_collect(cfg, key: str | None, *, plan_only: bool = False,
                   refresh: bool = False, client_factory=None) -> dict:
    from .energy_plan import build_energy_plan, energy_scope_key, parse_availability, availability_fingerprint
    if not key:
        raise AuthenticationError("La collecte mondiale exige une clé; aucune bascule vers preview")
    store = Store(cfg.database)
    run = store.start_run("authenticated", canonical(asdict(cfg) | {"database": str(cfg.database)}))
    client = (client_factory or Client)(cfg.api, key, lambda: store.reserve_request(
        cfg.api.min_interval_seconds, cfg.api.daily_request_budget))
    scope_id = None
    try:
        refs = References(store, client, run)
        previous_id = scope_for_key(store.db, energy_scope_key(cfg))
        previous = report_scope(store.db, previous_id)["plan"] if previous_id else {}
        if previous_id and not store.db.execute(
                "SELECT 1 FROM published_scopes WHERE scope_id=?", (previous_id,)).fetchone():
            publish(store.db, previous_id)
        plan, selections = build_energy_plan(cfg, store, client, run, refs)
        # Complete member list is registered before the first trade request.
        plan["required_roles"] = ["detail", "control"]
        plan["selections"] = [asdict(s) for s in selections]
        members = [(s, store.partition("authenticated", s.path("authenticated"),
                                       s.params("authenticated", cfg.api.max_records))) for s in selections]
        scope_id = store.register_scope(energy_scope_key(cfg), cfg.name, plan,
                                        [(pid, s.role) for s, pid in members], run)
        if plan_only:
            store.finish_run(run, "planned")
            return report_scope(store.db, scope_id)
        old, new = _datasets(previous), _datasets(plan)
        # Compare against the last verified plan when resuming an interrupted refresh.
        published = store.db.execute("SELECT summary FROM published_scopes WHERE scope_id=?", (previous_id,)).fetchone()
        publication = json.loads(published[0]) if published else None
        if publication:
            baseline = publication.get("source_versions")
            if baseline is not None:
                old = {(period, code): tuple(version) for period, code, version in baseline}
        changed = {k for k in old if old[k] != new.get(k)}
        completed = skipped = rows = 0
        for selection, pid in members:
            needs_refresh = refresh or any((selection.period, reporter) in changed
                                           for reporter in selection.reporters)
            if needs_refresh and publication and not refresh:
                completed_at = store.db.execute("SELECT updated_at FROM checkpoints WHERE partition_id=?", (pid,)).fetchone()
                if completed_at and completed_at[0] > publication["published_at"] and _datasets(previous) == new:
                    needs_refresh = False
            if not needs_refresh and store.completed(pid, require_verified=True):
                skipped += 1
                continue
            log.info("Collecte %s %s déclarants=%s produits=%s flux=M,X tous partenaires (%s/%s)",
                     selection.period, selection.role, len(selection.reporters), len(selection.products),
                     completed + skipped + 1, len(members))
            count = collect_partition(selection, cfg.api, "authenticated", store, client, refs, run, pid)
            completed += 1
            rows += count
            log.info("Comptage rapproché: %s lignes; %s/%s partitions traitées", count,
                     completed + skipped, len(members))
        final_evidence = []
        stable = True
        for snapshot in plan["availability_snapshots"]:
            period = str(snapshot["period"])
            r = client.get("/public/v1/getDA/C/A/HS", {"period": period})
            rid = store.raw(run, r, "availability")
            parsed = parse_availability(r.body, period)
            fingerprint = availability_fingerprint(parsed)
            initial = snapshot.get("fingerprint") or availability_fingerprint(snapshot["datasets"])
            same = fingerprint == initial
            stable = stable and same
            with store.db:
                store.db.execute("UPDATE raw_responses SET state='accepted' WHERE id=?", (rid,))
            final_evidence.append({"period": period, "before_response_id": snapshot["response_id"],
                                   "after_response_id": rid, "same_source_revision": same})
        store.set_scope_source_check(scope_id, stable, {"availability_checks": final_evidence})
        report = report_scope(store.db, scope_id)
        status = "complete_available" if report["all_verified"] else "requires_refresh"
        if report["all_verified"]:
            publish(store.db, scope_id)
        store.finish_run(run, status)
        report["collection"] = {"status": status, "completed": completed, "skipped": skipped,
                                "records_received": rows}
        return report
    except ApiError as e:
        status = "paused_quota" if "Budget quotidien" in str(e) else "failed"
        store.finish_run(run, status)
        if scope_id:
            report = report_scope(store.db, scope_id)
            report["collection"] = {"status": status, "error": str(e)}
            return report
        raise
    except BaseException as e:
        store.finish_run(run, "interrupted" if isinstance(e, (KeyboardInterrupt, SystemExit)) else "failed")
        raise
    finally:
        store.close()


def integrity_report(db) -> dict:
    """Independent raw/hash/row checks, without assigning missing cells a zero."""
    from .normalize import digest
    bad_hashes = [r[0] for r in db.execute("SELECT id,body,body_sha256 FROM raw_responses") if digest(r[1]) != r[2]]
    mismatches = db.execute("""SELECT c.trade_key FROM current_records c JOIN trade_versions v ON v.id=c.version_id
                                WHERE c.trade_key!=v.trade_key""").fetchall()
    return {"sqlite_integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
            "foreign_key_errors": len(db.execute("PRAGMA foreign_key_check").fetchall()),
            "bad_raw_hash_response_ids": bad_hashes, "current_key_mismatches": len(mismatches),
            "world_rows": db.execute("SELECT count(*) FROM current_trades WHERE partner_code=0").fetchone()[0],
            "bilateral_rows": db.execute("SELECT count(*) FROM current_trades WHERE partner_code!=0").fetchone()[0],
            "missing_quantities": db.execute("SELECT count(*) FROM current_trades WHERE quantity IS NULL").fetchone()[0],
            "true_numeric_zero_values": db.execute("SELECT count(*) FROM current_trades WHERE primary_value_usd=0").fetchone()[0],
            "note": "Les zéros sont ceux du fournisseur; aucune cellule absente n’est créée."}


def reconcile_chapter(db, scope_id: str) -> dict:
    """Compare published detail to separate chapter controls, never fabricate detail."""
    report = report_scope(db, scope_id)
    if not report["all_verified"]:
        return {"available": False, "reason": "coverage_not_verified"}
    rows = db.execute("""WITH detail AS (
        SELECT t.period,t.reporter_code,t.partner_code,t.flow,t.classification,
               count(*) AS detail_rows,count(t.primary_value_usd) AS valued_rows,
               sum(t.primary_value_usd) AS detail_value
        FROM current_trades t JOIN scope_members m ON m.partition_id=t.partition_id
        WHERE m.scope_id=? AND m.role='detail'
        GROUP BY t.period,t.reporter_code,t.partner_code,t.flow,t.classification)
        SELECT c.period,c.reporter_code,c.partner_code,c.flow,c.classification,
               c.primary_value_usd AS chapter_value,d.detail_rows,d.valued_rows,d.detail_value
        FROM current_trades c JOIN scope_members m ON m.partition_id=c.partition_id
        LEFT JOIN detail d ON d.period=c.period AND d.reporter_code=c.reporter_code
           AND d.partner_code=c.partner_code AND d.flow=c.flow AND d.classification=c.classification
        WHERE m.scope_id=? AND m.role='control'
        ORDER BY c.period,c.reporter_code,c.partner_code,c.flow""", (scope_id, scope_id)).fetchall()
    groups, examples = {}, []
    for row in rows:
        year, reporter, partner, flow, classification, control, detail_n, valued_n, detail = row
        label = f"{year}:{flow}:{'world' if partner == 0 else 'bilateral'}"
        stats = groups.setdefault(label, {"control_cells": 0, "unknown_value_cells": 0,
                                         "positive_residual_cells": 0, "negative_residual_cells": 0,
                                         "matched_cells": 0})
        stats["control_cells"] += 1
        if control is None or (detail_n is not None and valued_n != detail_n):
            stats["unknown_value_cells"] += 1
            continue
        # Empty SUM is zero only for this reconciliation arithmetic. It does not
        # create any trade observations or replace missing source measurements.
        residual = control - (detail if detail_n is not None else 0)
        tolerance = max(1.0, abs(control) * 1e-8)
        key = "matched_cells" if abs(residual) <= tolerance else (
            "positive_residual_cells" if residual > 0 else "negative_residual_cells")
        stats[key] += 1
        if abs(residual) > tolerance:
            examples.append({"period": year, "reporter": reporter, "partner": partner, "flow": flow,
                             "classification": classification, "chapter_value_usd": control,
                             "published_detail_value_usd": detail,
                             "residual_usd": residual})
    examples.sort(key=lambda x: abs(x["residual_usd"]), reverse=True)
    return {"available": True, "groups": groups, "largest_residuals": examples[:20],
            "note": "Un résidu peut refléter confidentialité, codes non standard ou agrégation. Aucun détail synthétique n’est ajouté. Monde/bilatéral et import/export restent séparés."}

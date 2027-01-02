"""Offline scope isolation and count-evidence tests; all data is synthetic."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from comtrade_intelligence.client import ApiError, Response
from comtrade_intelligence.coverage import read_snapshot, report_scope, scope_for_key, scope_record_ids
from comtrade_intelligence.normalize import canonical, digest
from comtrade_intelligence.store import Store, find_partition


def record(key: str, value: float = 100) -> dict:
    row = {"trade_key": digest(key), "primaryValue": value, "access_mode": "authenticated"}
    return row | {"record_hash": digest(canonical(row))}


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "coverage.sqlite3"
        self.store = Store(self.path)
        self.run = self.store.start_run("authenticated", "{}")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def partition(self, product: str, reporter: int | None = None, period: str | None = None) -> str:
        params = {"cmdCode": product, "maxRecords": 500}
        if reporter is not None:
            params["reporterCode"] = reporter
        if period is not None:
            params["period"] = period
        return self.store.partition("authenticated", "/data/v1/get/C/A/HS",
                                    params)

    def raw(self, kind: str, pid: str | None = None, body: bytes = b"{}") -> int:
        return self.store.raw(self.run, Response("https://comtradeapi.un.org/synthetic", body, "synthetic-time"), kind, pid)

    def accept(self, pid: str, rows: list[dict], verified: bool = True) -> int:
        count_id = self.raw("count", pid)
        response_id = self.raw("trade", pid)
        proof = {"count_response_id": count_id, "expected_count": len(rows),
                 "observed_count": len(rows),
                 "state": "verified_nonempty" if rows else "verified_empty"}
        self.store.apply(pid, self.run, response_id, rows, proof if verified else None)
        return response_id

    def scope(self, members, key="scope-a", plan=None):
        return self.store.register_scope(key, key, plan or {}, members, self.run)

    def availability(self):
        rid = self.raw("availability")
        with self.store.db:
            self.store.db.execute("UPDATE raw_responses SET state='accepted' WHERE id=?", (rid,))
        return rid

    def test_scope_identity_membership_and_export_roles_are_isolated(self):
        detail, control, outside = [self.partition(p) for p in ("270900", "27", "440111")]
        self.accept(detail, [record("detail")])
        self.accept(control, [record("control")])
        self.accept(outside, [record("outside")])
        scope_id = self.scope([(detail, "detail"), (control, "control")])
        other_scope = self.scope([(outside, "detail")], key="scope-b")
        report = report_scope(self.store.db, scope_id)
        self.assertTrue(report["all_verified"])
        self.assertEqual(report["partition_count"], 2)
        self.assertEqual(report["current_rows"], 2)
        self.assertEqual(scope_record_ids(self.store.db, scope_id), [detail])
        self.assertEqual(scope_record_ids(self.store.db, scope_id, "control"), [control])
        self.assertEqual(scope_record_ids(self.store.db, other_scope), [outside])
        self.assertEqual(scope_for_key(self.store.db, "scope-a"), scope_id)
        next_run = self.store.start_run("authenticated", "{}")
        same = self.store.register_scope("scope-a", "new label", {"version": 2},
                                        [(control, "control"), (detail, "detail")], next_run)
        self.assertEqual(scope_id, same)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM run_scopes WHERE scope_id=?", (scope_id,)).fetchone()[0], 2)
        self.assertEqual(report_scope(self.store.db, same)["plan"], {"version": 2})

    def test_uncollected_is_distinct_from_count_verified_empty(self):
        empty, absent = self.partition("270900"), self.partition("271600")
        self.accept(empty, [])
        scope_id = self.scope([(empty, "detail"), (absent, "detail")])
        report = report_scope(self.store.db, scope_id)
        self.assertEqual(report["counts"]["verified_empty"], 1)
        self.assertEqual(report["counts"]["not_collected"], 1)
        self.assertIsNone(report["expected_rows"])
        self.assertIsNone(report["observed_rows"])
        self.assertFalse(report["all_verified"])
        self.assertTrue(self.store.completed(empty, require_verified=True))
        self.assertFalse(self.store.completed(absent, require_verified=True))
        self.assertEqual(scope_record_ids(self.store.db, scope_id), [empty])

    def test_failed_or_running_refresh_never_reuses_old_verified_state(self):
        pid = self.partition("270900")
        self.accept(pid, [record("old")])
        scope_id = self.scope([(pid, "detail")])
        self.assertTrue(report_scope(self.store.db, scope_id)["all_verified"])
        with self.store.db:
            self.store.checkpoint(pid, self.run, "running")
        report = report_scope(self.store.db, scope_id)
        self.assertEqual(report["counts"]["running"], 1)
        self.assertEqual(report["current_rows"], 1)
        self.assertFalse(self.store.completed(pid, require_verified=True))
        self.assertEqual(scope_record_ids(self.store.db, scope_id), [])
        self.store.failed(pid, self.run, "SyntheticError", None)
        report = report_scope(self.store.db, scope_id)
        self.assertEqual(report["counts"]["failed"], 1)
        self.assertFalse(report["all_verified"])
        self.assertEqual(report["current_rows"], 1)

    def test_annual_scope_can_include_a_sample_key_without_double_counting(self):
        sample = self.partition("270900", reporter=251)
        annual = self.partition("270900", period="2023")
        self.accept(sample, [record("same")])
        sid = self.scope([(annual, "detail")], plan={"scope_kind": "energy_global", "periods": ["2023"]})
        row = record("same") | {"record_role": "detail"}
        row["record_hash"] = digest(canonical(row))
        self.accept(annual, [row])
        self.assertTrue(report_scope(self.store.db, sid)["all_verified"])
        self.assertEqual(report_scope(self.store.db, sid)["current_rows"], 1)
        self.assertTrue(self.store.completed(sample, require_verified=True))
        other = self.partition("270900", reporter=380)
        self.scope([(other, "detail")], key="another", plan={"scope_kind": "energy_global"})
        with self.assertRaises(sqlite3.IntegrityError):
            self.accept(other, [row])

    def test_published_snapshot_survives_failed_refresh(self):
        from comtrade_intelligence.collector import publish
        pid = self.partition("270900")
        self.accept(pid, [record("old")])
        sid = self.scope([(pid, "detail")], plan={"periods": ["2024"]})
        self.assertTrue(publish(self.store.db, sid))
        self.accept(pid, [record("new")])
        self.store.failed(pid, self.run, "SyntheticError", None)
        self.assertFalse(publish(self.store.db, sid))
        self.assertEqual(self.store.db.execute("SELECT trade_key FROM published_trades").fetchone()[0], record("old")["trade_key"])

    def test_legacy_success_does_not_become_count_verified(self):
        pid = self.partition("270900")
        self.accept(pid, [record("legacy")], verified=False)
        scope_id = self.scope([(pid, "detail")])
        self.assertTrue(self.store.completed(pid))
        self.assertFalse(self.store.completed(pid, require_verified=True))
        report = report_scope(self.store.db, scope_id)
        self.assertEqual(report["counts"]["legacy_unverified"], 1)
        self.assertFalse(report["all_verified"])

    def test_evidence_snapshot_checkpoint_and_raw_states_roll_back_together(self):
        pid = self.partition("270900")
        old_response = self.accept(pid, [record("same", 100)])
        scope_id = self.scope([(pid, "detail")])
        count_id, new_response = self.raw("count", pid), self.raw("trade", pid)
        self.store.db.execute("""CREATE TRIGGER fail_evidence BEFORE INSERT ON partition_evidence
            BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.apply(pid, self.run, new_response, [record("same", 200)],
                             {"count_response_id": count_id, "expected_count": 1,
                              "observed_count": 1, "state": "verified_nonempty"})
        self.assertTrue(self.store.completed(pid, require_verified=True))
        self.assertEqual(self.store.db.execute("SELECT primary_value_usd FROM current_trades").fetchone()[0], 100)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM partition_evidence").fetchone()[0], 1)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM trade_versions").fetchone()[0], 1)
        self.assertEqual(report_scope(self.store.db, scope_id)["partitions"][0]["response_id"], old_response)
        self.assertEqual([r[0] for r in self.store.db.execute("SELECT state FROM raw_responses WHERE id IN (?,?)", (count_id, new_response))], ["pending", "pending"])

    def test_inconsistent_or_unarchived_count_evidence_is_rejected(self):
        pid = self.partition("270900")
        count_id, response_id = self.raw("count", pid), self.raw("trade", pid)
        base = {"count_response_id": count_id, "expected_count": 1,
                "observed_count": 1, "state": "verified_nonempty"}
        for change in ({"expected_count": 2}, {"observed_count": True},
                       {"count_response_id": 99999}, {"count_response_id": response_id},
                       {"state": "verified_empty"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.store.apply(pid, self.run, response_id, [record("same")], base | change)
        self.assertFalse(self.store.completed(pid))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM current_records").fetchone()[0], 0)

    def test_count_proof_cannot_be_reused_from_another_partition_run_or_kind(self):
        pid, other = self.partition("270900"), self.partition("271600")
        response_id = self.raw("trade", pid)
        other_run = self.store.start_run("authenticated", "{}")
        stale_count = self.store.raw(other_run, Response("official", b"{}", "older"), "count", pid)
        rejected_count = self.raw("count", pid)
        with self.store.db:
            self.store.db.execute("UPDATE raw_responses SET state='rejected' WHERE id=?", (rejected_count,))
        for count_id in (self.raw("count", other), self.raw("trade", pid), stale_count, rejected_count):
            with self.subTest(count_id=count_id), self.assertRaises(ValueError):
                self.store.apply(pid, self.run, response_id, [record("same")],
                                 {"count_response_id": count_id, "expected_count": 1,
                                  "observed_count": 1, "state": "verified_nonempty"})
        wrong_trade = self.raw("trade", other)
        with self.assertRaises(ValueError):
            self.store.apply(pid, self.run, wrong_trade, [record("same")],
                             {"count_response_id": self.raw("count", pid), "expected_count": 1,
                              "observed_count": 1, "state": "verified_nonempty"})
        self.assertFalse(self.store.completed(pid, require_verified=True))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM current_records").fetchone()[0], 0)

    def test_snapshot_or_proof_tampering_removes_verified_status(self):
        pid = self.partition("270900")
        response_id = self.accept(pid, [record("one")])
        count_id = self.store.db.execute("SELECT count_response_id FROM partition_evidence WHERE response_id=?", (response_id,)).fetchone()[0]
        with self.store.db:
            self.store.db.execute("UPDATE current_records SET response_id=? WHERE partition_id=?", (count_id, pid))
        self.assertFalse(self.store.completed(pid, require_verified=True))
        with self.store.db:
            self.store.db.execute("UPDATE current_records SET response_id=? WHERE partition_id=?", (response_id, pid))
            self.store.db.execute("UPDATE raw_responses SET state='rejected' WHERE id=?", (count_id,))
        self.assertFalse(self.store.completed(pid, require_verified=True))

    def test_read_snapshot_keeps_export_gate_stable_during_concurrent_refresh(self):
        pid = self.partition("270900")
        self.accept(pid, [record("one")])
        scope_id = self.scope([(pid, "detail")])
        reader = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
        try:
            with read_snapshot(reader):
                self.assertTrue(report_scope(reader, scope_id)["all_verified"])
                self.store.failed(pid, self.run, "SyntheticFailure", None)
                self.assertTrue(report_scope(reader, scope_id)["all_verified"])
                self.assertEqual(scope_record_ids(reader, scope_id), [pid])
            self.assertFalse(report_scope(reader, scope_id)["all_verified"])
        finally:
            reader.close()

    def test_reference_cache_records_exact_snapshot_used_by_each_run(self):
        for label in ("old", "new"):
            payload = {"results": [{"id": label}]}
            self.store.reference("HS", self.run, Response("official", json.dumps(payload).encode(), label))
            cached, rid = self.store.cached_reference_with_id("HS")
            self.assertEqual(cached, payload)
            self.store.link_reference_usage(self.run, "HS", rid)
            self.store.link_reference_usage(self.run, "HS", rid)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM run_references").fetchone()[0], 2)
        self.assertEqual(self.store.cached_reference("HS"), {"results": [{"id": "new"}]})
        self.assertIsNone(self.store.cached_reference_with_id("missing"))
        with self.assertRaises(ValueError):
            self.store.link_reference_usage(self.run, "HS", 99999)

    def test_source_gaps_and_revision_check_remain_explicit(self):
        pid, available_id = self.partition("270900", 251, "2024"), self.availability()
        self.accept(pid, [])
        plan = {"requires_source_check": True, "dataset_coverage": [
            {"reporter": 251, "period": "2024", "state": "available", "availability_response_id": available_id},
            {"reporter": 842, "period": "2024", "state": "no_dataset_available", "availability_response_id": available_id},
        ]}
        scope_id = self.scope([(pid, "detail")], plan=plan)
        report = report_scope(self.store.db, scope_id)
        self.assertFalse(report["all_verified"])
        self.assertFalse(report["all_source_available"])
        self.assertEqual(report["source_gap_count"], 1)
        self.store.set_scope_source_check(scope_id, True, {"before": available_id, "after": available_id})
        self.assertTrue(report_scope(self.store.db, scope_id)["all_verified"])
        self.store.set_scope_source_check(scope_id, False, {"reason": "source_changed"})
        self.assertFalse(report_scope(self.store.db, scope_id)["all_verified"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM scope_source_checks").fetchone()[0], 2)

    def test_unknown_or_unsourced_availability_blocks_verification(self):
        pid = self.partition("270900")
        self.accept(pid, [])
        for state, rid in (("unknown", self.availability()), ("no_dataset_available", None), ("available", 99999)):
            with self.subTest(state=state, response_id=rid):
                scope_id = self.scope([(pid, "detail")], key=f"scope-{state}-{rid}", plan={
                    "dataset_coverage": [{"state": state, "availability_response_id": rid}]})
                report = report_scope(self.store.db, scope_id)
                self.assertFalse(report["all_verified"])
                self.assertEqual(report["unknown_source_count"], 1)

    def test_empty_plan_is_not_a_complete_available_dataset(self):
        scope_id = self.scope([])
        self.assertFalse(report_scope(self.store.db, scope_id)["all_verified"])
        for state, expected in (("available", False), ("no_dataset_available", True)):
            scope_id = self.scope([], key=state, plan={"dataset_coverage": [
                {"state": state, "availability_response_id": self.availability()}]})
            self.assertEqual(report_scope(self.store.db, scope_id)["all_verified"], expected)

    def test_available_dataset_requires_every_planned_role_for_country_period(self):
        detail = self.partition("270900", 251, "2024")
        wrong_control = self.partition("27", 842, "2024")
        control = self.partition("27", 251, "2024")
        for pid in (detail, wrong_control, control):
            self.accept(pid, [])
        plan = {"required_roles": ["detail", "control"], "dataset_coverage": [
            {"reporter": 251, "period": "2024", "state": "available", "availability_response_id": self.availability()}]}
        partial = self.scope([(detail, "detail"), (wrong_control, "control")], plan=plan)
        report = report_scope(self.store.db, partial)
        self.assertFalse(report["all_verified"])
        self.assertEqual(report["missing_plan_dataset_count"], 1)
        self.assertEqual(report["missing_plan_datasets"][0]["missing_roles"], ["control"])
        complete = self.scope([(detail, "detail"), (control, "control")], plan=plan)
        self.assertTrue(report_scope(self.store.db, complete)["all_verified"])
        with self.store.db:
            for pid in (detail, control):
                spec = json.loads(self.store.db.execute("SELECT request_json FROM partitions WHERE id=?", (pid,)).fetchone()[0])
                spec["params"]["reporterCode"] = "4,251,842"
                self.store.db.execute("UPDATE partitions SET request_json=? WHERE id=?", (canonical(spec), pid))
        plan["dataset_coverage"][0]["reporter_code"] = plan["dataset_coverage"][0].pop("reporter")
        batched = self.scope([(detail, "detail"), (control, "control")], plan=plan)
        self.assertTrue(report_scope(self.store.db, batched)["all_verified"])

    def test_late_check_on_old_scope_does_not_replace_latest_registered_scope(self):
        first, second = self.partition("270900"), self.partition("271600")
        old = self.scope([(first, "detail")])
        latest = self.scope([(second, "detail")])
        self.store.set_scope_source_check(old, True, {"source": "old"})
        self.assertEqual(scope_for_key(self.store.db, "scope-a"), latest)

    def test_read_only_lookup_finds_cap_independent_and_legacy_partition(self):
        pid = self.partition("270900")
        db = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
        try:
            self.assertEqual(find_partition(db, "authenticated", "/data/v1/get/C/A/HS",
                                            {"cmdCode": "270900", "maxRecords": 1000}), pid)
            self.assertIsNone(find_partition(db, "authenticated", "/data/v1/get/C/A/HS", {"cmdCode": "271600"}))
            self.assertIsNone(scope_for_key(db, "unknown"))
        finally:
            db.close()
        legacy = {"mode": "authenticated", "path": "/data/v1/get/C/A/HS",
                  "params": {"cmdCode": "271600", "maxRecords": 500}}
        legacy_id = digest(canonical(legacy))
        with self.store.db:
            self.store.db.execute("INSERT INTO partitions VALUES (?,?,?)", (legacy_id, "authenticated", canonical(legacy)))
        self.assertEqual(self.store.find_partition("authenticated", legacy["path"], {"cmdCode": "271600", "maxRecords": 1000}), legacy_id)
        duplicate = legacy | {"params": {"cmdCode": "271600", "maxRecords": 2000}}
        with self.store.db:
            self.store.db.execute("INSERT INTO partitions VALUES (?,?,?)", (digest(canonical(duplicate)), "authenticated", canonical(duplicate)))
        with self.assertRaises(ApiError):
            self.store.find_partition("authenticated", legacy["path"], {"cmdCode": "271600"})

    def test_old_database_additive_upgrade_leaves_rows_legacy_unverified(self):
        pid = self.partition("270900")
        self.accept(pid, [record("old")], verified=False)
        # Simulate the old schema by dropping only additive tables. Reopening
        # creates them without rewriting accepted raw responses or checkpoints.
        for table in ("run_references", "partition_evidence", "scope_source_checks", "run_scopes", "scope_members", "scopes"):
            self.store.db.execute(f"DROP TABLE {table}")
        self.store.close()
        self.store = Store(self.path)
        self.assertTrue(self.store.completed(pid))
        self.assertFalse(self.store.completed(pid, require_verified=True))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM current_records").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()

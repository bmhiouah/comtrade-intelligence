"""Offline planning tests; fixture observations are never ingested as trade data."""

from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from comtrade_intelligence.client import Response
from comtrade_intelligence.config import ApiConfig, ConfigError
from comtrade_intelligence.energy_plan import (
    AVAILABILITY_PATH, EnergyConfig, availability_fingerprint, build_energy_plan,
    energy_scope_key, load_energy_config, parse_availability,
)
from comtrade_intelligence.normalize import DataError, TruncationError

PROJECT = Path(__file__).resolve().parents[1]


def dataset(reporter=251, revision="H6", period="2024", **changes):
    return dict(datasetCode=20_000_000 + int(reporter), typeCode="C", freqCode="A",
                period=int(period), reporterCode=reporter, reporterISO="FIX",
                reporterDesc="Fixture country", classificationCode=revision,
                classificationSearchCode="HS", isOriginalClassification=True,
                totalRecords=1234, datasetChecksum=-1954541550,
                firstReleased="2025-01-01T00:00:00", lastReleased="2026-01-01T00:00:00",
                isExtendedFlowCode=True, isExtendedPartnerCode=True) | changes


def body(rows, **changes):
    return json.dumps(dict(data=rows, count=len(rows), error="", elapsedTime="0.1 secs")
                      | changes).encode()


def products(*codes):
    rows = [{"id": "27", "text": "27 - Fixture chapter", "isLeaf": "0", "aggrlevel": 2}]
    rows += [{"id": parent, "text": parent + " - Fixture heading", "isLeaf": "0", "aggrlevel": 4}
             for parent in sorted({code[:4] for code in codes})]
    rows += [{"id": code, "text": code + " - Fixture product", "parent": code[:4],
              "isLeaf": "1", "aggrlevel": 6, "standardUnitAbbr": "kg"} for code in codes]
    return {"results": rows}


class FakeReferences:
    def __init__(self):
        self.calls = []
        self.payloads = {
            "Reporters": {"results": [{"id": str(i), "text": f"Fixture {i}"} for i in range(1, 9)]},
            "H6": products("271012", "271600"), "H5": products("270900"),
        }

    def get(self, name):
        self.calls.append(name)
        return self.payloads[name]


class FakeDatabase:
    def __init__(self, store):
        self.store = store

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params):
        if sql != "UPDATE raw_responses SET state=? WHERE id=?":
            raise AssertionError("Unexpected database write")
        state, rid = params
        self.store.rows[rid]["state"] = state


class FakeStore:
    def __init__(self):
        self.rows = {}
        self.db = FakeDatabase(self)

    def raw(self, run_id, response, kind):
        rid = len(self.rows) + 1
        self.rows[rid] = dict(run_id=run_id, response=response, kind=kind, state="pending")
        return rid


class FakeClient:
    def __init__(self, payloads):
        self.payloads, self.calls = payloads, []

    def get(self, path, params, authenticated=False):
        self.calls.append((path, params, authenticated))
        if path != AVAILABILITY_PATH or authenticated:
            raise AssertionError("Only public availability metadata may be requested")
        period = params["period"]
        return Response("https://comtradeapi.un.org" + path + "?period=" + period,
                        self.payloads[period], "2026-12-29T12:00:00+00:00")


class ConfigurationTests(unittest.TestCase):
    def test_supplied_config_is_explicit_and_local(self):
        cfg = load_energy_config(PROJECT / "configs/energy_world_2024_2025.toml")
        self.assertEqual(cfg.periods, ("2024", "2025"))
        self.assertEqual(cfg.database, PROJECT / "data/comtrade.sqlite3")
        self.assertEqual((cfg.chapter, cfg.reporter_batch_size), ("27", 5))
        self.assertEqual(cfg.api.mode, "authenticated")
        self.assertEqual(cfg.api.max_records, 100_000)
        self.assertEqual(cfg.api.daily_request_budget, 450)
        self.assertEqual(cfg.api.min_interval_seconds, 2)
        self.assertEqual(json.loads(cfg.snapshot())["database"], str(cfg.database))

    def test_scope_identity_ignores_local_and_operational_settings(self):
        cfg = load_energy_config(PROJECT / "configs/energy_world_2024_2025.toml")
        changed = replace(cfg, name="Another label", database=Path("elsewhere.sqlite3"),
                          periods=tuple(reversed(cfg.periods)), reporter_batch_size=1,
                          api=replace(cfg.api, max_records=1000, daily_request_budget=1))
        self.assertEqual(energy_scope_key(cfg), energy_scope_key(changed))
        self.assertNotEqual(energy_scope_key(cfg), energy_scope_key(replace(cfg, periods=("2024",))))
        self.assertNotEqual(energy_scope_key(cfg), energy_scope_key(replace(cfg, chapter="26")))

    def test_invalid_config_fails_before_metadata_requests(self):
        text = (PROJECT / "configs/energy_world_2024_2025.toml").read_text()
        changes = [("reporter_batch_size = 5", "reporter_batch_size = true"),
                   ("reporter_batch_size = 5", "reporter_batch_size = 6"),
                   ('partners = "all"', 'partners = [0]'),
                   ('classification = "HS"', 'classification = "H6"'),
                   ('frequency = "A"', 'frequency = "M"'),
                   ('mode = "authenticated"', 'mode = "preview"'),
                   ('periods = ["2024", "2025"]', 'periods = ["2024", "2024"]'),
                   ("daily_request_budget = 450", "daily_request_budget = 501"),
                   ("max_records = 100000", "max_records = 100001"),
                   ("min_interval_seconds = 2.0", "min_interval_seconds = nan")]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "energy.toml"
            for old, new in changes:
                with self.subTest(new=new):
                    path.write_text(text.replace(old, new))
                    with self.assertRaises(ConfigError):
                        load_energy_config(path)


class AvailabilityTests(unittest.TestCase):
    def test_valid_availability_normalizes_codes_and_sorts(self):
        rows = parse_availability(body([dataset(251), dataset("36", datasetCode="123")]), "2024")
        self.assertEqual([row["reporterCode"] for row in rows], [36, 251])
        self.assertEqual(rows[0]["datasetCode"], 123)
        self.assertEqual(rows[0]["period"], "2024")
        self.assertEqual(parse_availability(body([]), "2024"), [])

    def test_strict_envelope_count_and_continuation(self):
        for payload in [b"not json", b"[]", b'{}', body([], count=True),
                        body([dataset()], count=0), body([dataset()], error="Bad query"),
                        body([dataset()], data={})]:
            with self.subTest(payload=payload), self.assertRaises(DataError):
                parse_availability(payload, "2024")
        for payload in [body([], count=500), body([dataset()] * 500),
                        body([], nextLink="https://example.invalid/next"),
                        body([], has_more=True), body([], continuationToken="token")]:
            with self.subTest(payload=payload[:100]), self.assertRaises(TruncationError):
                parse_availability(payload, "2024")

    def test_wrong_selection_duplicates_and_invalid_source_provenance(self):
        variants = [dict(period=2025), dict(freqCode="M"), dict(typeCode="S"),
                    dict(classificationCode="HS"), dict(classificationSearchCode="H6"),
                    dict(isOriginalClassification=False), dict(reporterCode=0),
                    dict(datasetCode=None), dict(datasetChecksum=True),
                    dict(totalRecords=-1), dict(lastReleased=None),
                    dict(isExtendedFlowCode="true")]
        for changes in variants:
            with self.subTest(changes=changes), self.assertRaises(DataError):
                parse_availability(body([dataset(**changes)]), "2024")
        with self.assertRaisesRegex(DataError, "doublon"):
            parse_availability(body([dataset(), dataset(datasetCode=222)]), "2024")

    def test_fingerprint_tracks_revisions_but_ignores_timing_order_and_labels(self):
        rows = [dataset(251), dataset(36)]
        expected = availability_fingerprint(body(rows))
        reordered = json.loads(body(list(reversed(rows)), elapsedTime="2 secs"))
        reordered["data"][0]["reporterDesc"] = "New translation"
        self.assertEqual(expected, availability_fingerprint(reordered))
        self.assertEqual(expected, availability_fingerprint(parse_availability(body(rows), "2024")))
        for changes in [dict(datasetChecksum=17), dict(lastReleased="2026-12-29T00:00:00"),
                        dict(totalRecords=12), dict(classificationCode="H5")]:
            self.assertNotEqual(expected, availability_fingerprint(body([dataset(251, **changes), dataset(36)])))


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.cfg = EnergyConfig("Fixture", Path("unused.sqlite3"), ("2024", "2025"),
                                ApiConfig(mode="authenticated", max_records=100_000,
                                          max_partitions=1000))
        self.store, self.refs = FakeStore(), FakeReferences()
        self.client = FakeClient({"2024": body([dataset(i) for i in range(1, 7)]
                                              + [dataset(7, "H5"), dataset(999, "H5")]),
                                  "2025": body([dataset(1, period="2025")])})

    def test_batches_use_actual_revision_all_leaves_both_flows_and_all_partners(self):
        plan, selections = build_energy_plan(self.cfg, self.store, self.client, "run", self.refs)
        self.assertEqual(len(selections), 8)  # 3 groups in 2024, 1 in 2025; each detail + control.
        details = [selection for selection in selections if selection.role == "detail"]
        for selection in selections:
            self.assertEqual(selection.classification, "HS")
            self.assertEqual(selection.flows, ("M", "X"))
            self.assertIsNone(selection.partners)
            self.assertLessEqual(len(selection.reporters), 5)
            expected = ("27",) if selection.role == "control" else tuple(
                row["code"] for row in plan["product_catalogue"][selection.expected_classification])
            self.assertEqual(selection.products, expected)
        self.assertIn((1, 2, 3, 4, 5), [s.reporters for s in details])
        self.assertIn((7, 999), [s.reporters for s in details])
        self.assertEqual(set(plan["product_catalogue"]), {"H5", "H6"})
        self.assertEqual(self.refs.calls.count("H6"), 1)
        self.assertEqual(self.client.calls, [(AVAILABILITY_PATH, {"period": "2024"}, False),
                                            (AVAILABILITY_PATH, {"period": "2025"}, False)])
        self.assertTrue(all(row["kind"] == "availability" and row["state"] == "accepted"
                            for row in self.store.rows.values()))
        self.assertTrue(plan["requires_source_check"])
        self.assertFalse(plan["source_revision_verified"])
        self.assertEqual(plan["estimate"]["requests"], 20)
        self.assertEqual(plan["estimate"]["minimum_duration_seconds"], 720)
        self.assertEqual(plan["estimate"]["minimum_budget_days"], 1)
        json.dumps(plan, allow_nan=False)  # No Path/tuple/dataclass leaks in exported manifest.

    def test_catalogue_gaps_and_unknown_da_reporters_keep_official_evidence(self):
        plan, _ = build_energy_plan(self.cfg, self.store, self.client, "run", self.refs)
        entries = {(row["period"], row["reporter_code"]): row for row in plan["dataset_coverage"]}
        self.assertEqual(entries["2024", 8]["state"], "no_dataset_available")
        self.assertEqual(entries["2024", 999]["state"], "available")
        self.assertFalse(entries["2024", 999]["reporter_in_reference"])
        self.assertEqual(entries["2024", 999]["availability_response_id"], 1)
        self.assertEqual(entries["2025", 8]["availability_response_id"], 2)
        self.assertEqual(plan["warnings"][0]["reporter_code"], 999)
        for snapshot in plan["availability_snapshots"]:
            self.assertEqual(snapshot["fingerprint"], availability_fingerprint(snapshot["datasets"]))

    def test_invalid_availability_is_archived_and_rejected(self):
        self.client.payloads["2024"] = body([dataset(period="2025")])
        with self.assertRaises(DataError):
            build_energy_plan(self.cfg, self.store, self.client, "run", self.refs)
        self.assertEqual(len(self.store.rows), 1)
        self.assertEqual(self.store.rows[1]["state"], "rejected")

    def test_invalid_catalogue_rejects_provenance_and_does_not_make_selections(self):
        self.refs.payloads["H6"]["results"][-1]["isLeaf"] = "0"
        with self.assertRaises(DataError):
            build_energy_plan(self.cfg, self.store, self.client, "run", self.refs)
        self.assertEqual(self.store.rows[1]["state"], "rejected")

    def test_empty_available_catalogue_has_gaps_and_no_trade_requests(self):
        self.client.payloads = {period: body([]) for period in self.cfg.periods}
        plan, selections = build_energy_plan(self.cfg, self.store, self.client, "run", self.refs)
        self.assertEqual(selections, [])
        self.assertEqual(len(plan["dataset_coverage"]), 16)
        self.assertTrue(all(row["state"] == "no_dataset_available" for row in plan["dataset_coverage"]))
        self.assertEqual(plan["estimate"]["requests"], 4)

    def test_plan_limit_is_checked_and_changes_in_batching_do_not_change_intent(self):
        cfg = replace(self.cfg, api=replace(self.cfg.api, max_partitions=1))
        with self.assertRaises(ConfigError):
            build_energy_plan(cfg, self.store, self.client, "run", self.refs)
        self.assertEqual(energy_scope_key(self.cfg), energy_scope_key(replace(self.cfg, reporter_batch_size=1)))


if __name__ == "__main__":
    unittest.main()

"""Offline correctness tests. Synthetic observations are never presented as real data."""

from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
import urllib.error
from dataclasses import replace
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from comtrade_intelligence.client import ApiError, AuthenticationError, Client, Response, retry_after
from comtrade_intelligence.config import ApiConfig, ConfigError, Partition, load_config
from comtrade_intelligence.normalize import DataError, TruncationError, normalize, canonical, digest, expected_count
from comtrade_intelligence.pipeline import References, ingest
from comtrade_intelligence.secrets import get_api_key
from comtrade_intelligence.store import Store

PROJECT = Path(__file__).resolve().parents[1]
PART = Partition("HS", "A", "2023", 251, 0, "M", "270900")


def observation(**changes):
    row = dict(typeCode="C", freqCode="A", period="2023", reporterCode=251,
               flowCode="M", partnerCode=0, partner2Code=0, classificationCode="H6",
               classificationSearchCode="HS", cmdCode="270900", customsCode="C00",
               motCode=0, mosCode="0", primaryValue=100.0, cifvalue=100.0,
               fobvalue=None, netWgt=0.0, grossWgt=None, qty=0.0,
               qtyUnitCode=8, qtyUnitAbbr="kg", altQty=None, altQtyUnitCode=-1,
               isQtyEstimated=False, isNetWgtEstimated=True, isReported=True,
               isAggregate=False, isOriginalClassification=True)
    return row | changes


def body(rows=None, **extra):
    rows = [observation()] if rows is None else rows
    return json.dumps(dict(data=rows, count=len(rows), error="") | extra).encode()


class NormalizeTests(unittest.TestCase):
    def test_missing_is_not_zero_and_estimates_survive(self):
        r = normalize(body(), PART, "authenticated", 500)[0]
        self.assertEqual(r["qty"], 0)
        self.assertEqual(r["netWgt"], 0)
        self.assertIsNone(r["fobvalue"])
        self.assertTrue(r["isNetWgtEstimated"])
        self.assertFalse(r["qty_missing_unit"])
        for unit in [-1, None]:
            r = normalize(body([observation(qtyUnitCode=unit)]), PART, "authenticated", 500)[0]
            self.assertIsNone(r["qty"])
            self.assertTrue(r["qty_missing_unit"])

    def test_classification_and_leading_zero_preserved(self):
        part = replace(PART, product="010121")
        r = normalize(body([observation(cmdCode="010121")]), part, "preview", 500)[0]
        self.assertEqual(r["cmdCode"], "010121")
        self.assertEqual(r["classificationCode"], "H6")

    def test_actual_revision_must_match_explicit_selection(self):
        with self.assertRaises(DataError):
            normalize(body(), replace(PART, classification="H5"), "authenticated", 500)

    def test_duplicate_key_fails(self):
        with self.assertRaisesRegex(DataError, "double"):
            normalize(body([observation(), observation(primaryValue=200)]), PART, "preview", 500)

    def test_no_coercion_of_bool_into_measure(self):
        for changes in [{"primaryValue": True}, {"primaryValue": -1},
                        {"primaryValue": float("nan")}, {"primaryValue": "10"},
                        {"isQtyEstimated": "false"}]:
            with self.subTest(changes=changes), self.assertRaises(DataError):
                normalize(body([observation(**changes)]), PART, "preview", 500)

    def test_truncation_at_cap_or_count_larger_than_response(self):
        for payload in [body(count=500), body(count=2), body([observation(), observation()], count=2)]:
            with self.assertRaises(TruncationError):
                normalize(payload, PART, "preview", 2)

    def test_reject_api_error_invalid_envelope_and_inconsistent_count(self):
        for payload in [b"not json", b"[]", b'{}', body(error="bad query"), body(count=0)]:
            with self.subTest(payload=payload), self.assertRaises(DataError):
                normalize(payload, PART, "preview", 500)

    def test_filters_checked_on_returned_rows(self):
        for changes in [{"reporterCode": 842}, {"partnerCode": 156}, {"partner2Code": 156},
                        {"customsCode": "C01"}, {"motCode": 1000}, {"period": "2024"},
                        {"cmdCode": "27"}, {"flowCode": "X"}, {"mosCode": None}]:
            with self.subTest(changes=changes), self.assertRaises(DataError):
                normalize(body([observation(**changes)]), PART, "preview", 500)

    def test_independent_count_schema_and_continuation_are_strict(self):
        self.assertEqual(expected_count(b'{"count":12,"data":{},"error":""}'), 12)
        for invalid in [body(), b'{"count":true,"data":{}}', b'{"count":-1,"data":{}}']:
            with self.assertRaises(DataError):
                expected_count(invalid)
        for flag in [{"more": True}, {"nextLink": "continuation"}, {"hasMore": True}]:
            with self.assertRaises(TruncationError):
                normalize(body(**flag), PART, "authenticated", 500)

    def test_preview_and_authenticated_keys_are_separate(self):
        a = normalize(body(), PART, "preview", 500)[0]
        b = normalize(body(), PART, "authenticated", 500)[0]
        self.assertNotEqual(a["trade_key"], b["trade_key"])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "test.sqlite3")
        self.run = self.store.start_run("authenticated", "{}")
        self.pid = self.store.partition("authenticated", PART.path("authenticated"), PART.params("authenticated", 500))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def apply_body(self, data):
        response = Response("https://comtradeapi.un.org/data/v1/get/C/A/HS", data,
                            datetime.now(UTC).isoformat())
        rid = self.store.raw(self.run, response, "trade", self.pid)
        rows = normalize(data, PART, "authenticated", 500)
        self.store.apply(self.pid, self.run, rid, rows)
        return rid

    def count(self, table):
        return self.store.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def test_idempotency_and_new_revision_and_reversion(self):
        self.apply_body(body())
        self.apply_body(body())
        self.assertEqual(self.count("current_records"), 1)
        self.assertEqual(self.count("trade_versions"), 1)
        self.assertEqual(self.count("raw_responses"), 2)
        self.apply_body(body([observation(primaryValue=150)]))
        self.assertEqual(self.count("trade_versions"), 2)
        self.assertEqual(self.store.db.execute("SELECT primary_value_usd FROM current_trades").fetchone()[0], 150)
        self.apply_body(body())
        self.assertEqual(self.count("trade_versions"), 2)
        self.assertEqual(self.count("response_rows"), 4)
        self.assertEqual(self.store.db.execute("SELECT primary_value_usd FROM current_trades").fetchone()[0], 100)

    def test_transaction_rollback_preserves_previous_snapshot_checkpoint_and_raw(self):
        self.apply_body(body())
        rid = self.store.raw(self.run, Response("official", body([observation(primaryValue=200)]), "later"), "trade", self.pid)
        rows = normalize(body([observation(primaryValue=200)]), PART, "authenticated", 500)
        # Force a late failure after DELETE + version insert, proving rollback.
        self.store.db.execute("""CREATE TRIGGER fail_snapshot BEFORE INSERT ON current_records
                                BEGIN SELECT RAISE(ABORT, 'injected failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.apply(self.pid, self.run, rid, rows)
        self.assertEqual(self.count("current_records"), 1)
        self.assertEqual(self.count("trade_versions"), 1)
        self.assertTrue(self.store.completed(self.pid))
        self.assertEqual(self.store.db.execute("SELECT primary_value_usd FROM current_trades").fetchone()[0], 100)
        self.assertEqual(self.store.db.execute("SELECT state FROM raw_responses WHERE id=?", (rid,)).fetchone()[0], "pending")
        self.store.failed(self.pid, self.run, "IntegrityError", rid)
        self.assertFalse(self.store.completed(self.pid))
        self.assertEqual(self.store.db.execute("SELECT state FROM raw_responses WHERE id=?", (rid,)).fetchone()[0], "rejected")

    def test_empty_refresh_removes_current_without_inventing_zero_or_losing_history(self):
        self.apply_body(body())
        self.apply_body(body([]))
        self.assertEqual(self.count("current_records"), 0)
        self.assertEqual(self.count("trade_versions"), 1)
        self.assertTrue(self.store.completed(self.pid))
        self.assertEqual(self.store.db.execute("SELECT row_count FROM checkpoints").fetchone()[0], 0)

    def test_overlapping_selectors_are_rejected(self):
        self.apply_body(body())
        other_pid = self.store.partition("authenticated", PART.path("authenticated"), {"different": "selector"})
        rid = self.store.raw(self.run, Response("official", body(), "later"), "trade", other_pid)
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.apply(other_pid, self.run, rid, normalize(body(), PART, "authenticated", 500))
        self.assertEqual(self.count("current_records"), 1)
        self.assertFalse(self.store.completed(other_pid))

    def test_partition_identity_ignores_cap_and_reuses_legacy_ids(self):
        params = PART.params("authenticated", 500)
        self.assertEqual(self.pid, self.store.partition("authenticated", PART.path("authenticated"), params | {"maxRecords": 1000}))
        self.assertEqual(self.pid, self.store.partition("authenticated", PART.path("authenticated"), params | {"includeDesc": "false"}))
        legacy_params = params | {"reporterCode": 842}
        legacy_spec = canonical({"mode": "authenticated", "path": PART.path("authenticated"), "params": legacy_params})
        legacy_id = digest(legacy_spec)
        with self.store.db:
            self.store.db.execute("INSERT INTO partitions VALUES (?,?,?)", (legacy_id, "authenticated", legacy_spec))
        self.assertEqual(legacy_id, self.store.partition("authenticated", PART.path("authenticated"), legacy_params | {"maxRecords": 2000}))

    def test_rate_limit_and_budget_persist_between_connections(self):
        self.assertAlmostEqual(self.store.reserve_request(36, 2), 0, delta=0.1)
        self.store.close()
        self.store = Store(Path(self.tmp.name) / "test.sqlite3")
        self.assertGreater(self.store.reserve_request(36, 2), 35)
        with self.assertRaisesRegex(ApiError, "Budget"):
            self.store.reserve_request(36, 2)


class FakeResponse:
    status = 200

    def read(self):
        return body()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class ClientTests(unittest.TestCase):
    def test_header_auth_never_in_url_and_no_key_for_references(self):
        requests = []

        def opener(request, **kwargs):
            requests.append(request)
            return FakeResponse()

        c = Client(ApiConfig(), "synthetic-test-key", lambda: 0, opener=opener)
        c.get("/data/v1/get/C/A/HS", {"reporterCode": 251}, authenticated=True)
        c.get("/files/v1/app/reference/Reporters.json")
        self.assertEqual(requests[0].get_header("Ocp-apim-subscription-key"), "synthetic-test-key")
        self.assertNotIn("synthetic-test-key", requests[0].full_url)
        self.assertIsNone(requests[1].get_header("Ocp-apim-subscription-key"))

    def test_malformed_credential_rejected_without_echo(self):
        with self.assertRaises(AuthenticationError) as e:
            Client(ApiConfig(), "synthetic-secret\nheader", lambda: 0)
        self.assertNotIn("synthetic-secret", str(e.exception))

    def test_auth_errors_are_not_retried_or_echoed(self):
        for status in [401, 403]:
            calls = []

            def opener(request, **kwargs):
                calls.append(request)
                raise urllib.error.HTTPError(request.full_url, status, "synthetic-secret", {}, io.BytesIO(b"synthetic-secret"))

            c = Client(ApiConfig(), "synthetic-secret", lambda: 0, opener=opener)
            with self.assertRaises(AuthenticationError) as e:
                c.get("/data/v1/get/C/A/HS", authenticated=True)
            self.assertNotIn("synthetic-secret", str(e.exception))
            self.assertEqual(len(calls), 1)

    def test_retry_after_and_server_error_then_success(self):
        for status in [429, 503]:
            calls, sleeps = [], []

            def opener(request, **kwargs):
                calls.append(request)
                if len(calls) == 1:
                    raise urllib.error.HTTPError(request.full_url, status, "error", {"Retry-After": "7"}, io.BytesIO())
                return FakeResponse()

            c = Client(ApiConfig(), None, lambda: 0, opener=opener, sleep=sleeps.append)
            self.assertEqual(c.get("/public/v1/preview/C/A/HS").status, 200)
            self.assertEqual(len(calls), 2)
            self.assertEqual(sleeps, [7.0])

    def test_retry_is_bounded_and_400_not_retried(self):
        for status, expected in [(400, 1), (503, 3)]:
            calls = []

            def opener(request, **kwargs):
                calls.append(request)
                raise urllib.error.HTTPError(request.full_url, status, "error", {}, io.BytesIO())

            with self.assertRaises(ApiError):
                Client(ApiConfig(max_attempts=3), None, lambda: 0,
                       opener=opener, sleep=lambda _: None).get("/public/v1/preview/C/A/HS")
            self.assertEqual(len(calls), expected)

    def test_retry_after_http_date(self):
        now = datetime(2026, 1, 1, tzinfo=UTC)
        date = (now + timedelta(seconds=90)).strftime("%a, %d %b %Y %H:%M:%S GMT")
        self.assertEqual(retry_after(date, now), 90)
        self.assertEqual(retry_after("nonsense"), 0)


class ConfigTests(unittest.TestCase):
    def test_default_plan_has_twelve_singleton_partitions(self):
        cfg = load_config(PROJECT / "configs/energy.toml")
        self.assertEqual(len(cfg.partitions()), 12)
        self.assertEqual(len({x.product for x in cfg.partitions()}), 6)

    def test_bad_config_and_csv_fail_clearly(self):
        source = (PROJECT / "configs/energy.toml").read_text()
        products = (PROJECT / "configs/energy_products.csv").read_text()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for change in [lambda s: s.replace('frequency = "A"', 'frequency = "Q"'),
                           lambda s: s.replace('periods = ["2023"]', 'periods = ["2023", "2023"]'),
                           lambda s: s.replace('partners = [0]', 'partners = [0, 156]'),
                           lambda s: s.replace('max_records = 500', 'max_records = true'),
                           lambda s: s + '\nunknown_option = 3\n']:
                (root / "energy.toml").write_text(change(source))
                (root / "energy_products.csv").write_text(products)
                with self.assertRaises(ConfigError):
                    load_config(root / "energy.toml")
            (root / "energy.toml").write_text(source)
            for csv in ['code,label_fr\n27,Chapitre\n', 'code,label_fr\n270900,A\n270900,B\n',
                        'wrong,header\n', 'code,label_fr\n270900\n']:
                (root / "energy_products.csv").write_text(csv)
                with self.assertRaises(ConfigError):
                    load_config(root / "energy.toml")

    def test_credentials_only_local_named_key_and_env_takes_precedence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text('OTHER_TOKEN=ignored\nCOMTRADE_API_KEY="synthetic-file-key"\n')
            with patch.dict("os.environ", {}, clear=True):
                self.assertEqual(get_api_key(root), "synthetic-file-key")
            with patch.dict("os.environ", {"COMTRADE_API_KEY": "synthetic-env-key"}, clear=True):
                self.assertEqual(get_api_key(root), "synthetic-env-key")


class PipelineTests(unittest.TestCase):
    def test_resume_skips_completed_partitions_refresh_is_idempotent_and_failure_retries(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = replace(load_config(PROJECT / "configs/energy.toml"), database=Path(directory) / "test.db")
            cfg = replace(cfg, flows=("M",), products=(cfg.products[1],))
            calls, fail = [], [False]

            class FakeClient:
                def __init__(self, *args):
                    pass

                def get(self, path, params, authenticated):
                    calls.append(params)
                    if fail[0]:
                        raise ApiError("synthetic transport failure")
                    return Response("https://comtradeapi.un.org" + path, json.dumps({"count": 1, "data": {}, "error": ""}).encode() if params.get("countOnly") else body(), datetime.now(UTC).isoformat())

            with patch("comtrade_intelligence.pipeline.References.validate"), patch("comtrade_intelligence.pipeline.References.products"), patch("comtrade_intelligence.pipeline.References.units"):
                first = ingest(cfg, "synthetic-key", client_factory=FakeClient)
                second = ingest(cfg, "synthetic-key", client_factory=FakeClient)
                self.assertEqual((first.completed, second.skipped, len(calls)), (1, 1, 2))
                third = ingest(cfg, "synthetic-key", refresh=True, client_factory=FakeClient)
                self.assertEqual(third.records_received, 1)
                fail[0] = True
                with self.assertRaises(ApiError):
                    ingest(cfg, "synthetic-key", refresh=True, client_factory=FakeClient)
                with closing(sqlite3.connect(cfg.database)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM current_trades").fetchone()[0], 1)
                    self.assertEqual(db.execute("SELECT status FROM checkpoints").fetchone()[0], "failed")
                fail[0] = False
                fourth = ingest(cfg, "synthetic-key", client_factory=FakeClient)
                self.assertEqual(fourth.completed, 1)
            with closing(sqlite3.connect(cfg.database)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM trade_versions").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT count(*) FROM current_trades").fetchone()[0], 1)

    def test_cap_change_refreshes_same_partition_with_nonempty_and_empty_response(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = replace(load_config(PROJECT / "configs/energy.toml"), database=Path(directory) / "test.db")
            cfg = replace(cfg, flows=("M",), products=(cfg.products[1],))
            response_rows = [[observation()]]

            class FakeClient:
                def __init__(self, *args):
                    pass

                def get(self, path, params, authenticated):
                    return Response("official", json.dumps({"count": len(response_rows[0]), "data": {}, "error": ""}).encode() if params.get("countOnly") else body(response_rows[0]), "now")

            with patch("comtrade_intelligence.pipeline.References.validate"), patch("comtrade_intelligence.pipeline.References.products"), patch("comtrade_intelligence.pipeline.References.units"):
                ingest(cfg, "synthetic-key", client_factory=FakeClient)
                cfg = replace(cfg, api=replace(cfg.api, max_records=1000))
                result = ingest(cfg, "synthetic-key", refresh=True, client_factory=FakeClient)
                self.assertEqual(result.records_received, 1)
                with closing(sqlite3.connect(cfg.database)) as db:
                    self.assertEqual(db.execute("SELECT count(*) FROM current_records").fetchone()[0], 1)
                response_rows[0] = []
                cfg = replace(cfg, api=replace(cfg.api, max_records=2000))
                result = ingest(cfg, "synthetic-key", refresh=True, client_factory=FakeClient)
                self.assertEqual(result.records_received, 0)
            with closing(sqlite3.connect(cfg.database)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM partitions").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT count(*) FROM current_records").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT count(*) FROM trade_versions").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT row_count FROM checkpoints").fetchone()[0], 0)

    def test_truncated_response_preserved_but_never_checkpointed_complete(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = replace(load_config(PROJECT / "configs/energy.toml"), database=Path(directory) / "test.db")
            cfg = replace(cfg, flows=("M",), products=(cfg.products[1],))

            class FakeClient:
                def __init__(self, *args):
                    pass

                def get(self, path, params, authenticated):
                    return Response("official", json.dumps({"count": 500, "data": {}, "error": ""}).encode() if params.get("countOnly") else body(count=500), "now")

            with patch("comtrade_intelligence.pipeline.References.validate"), self.assertRaises(TruncationError):
                ingest(cfg, "synthetic-key", client_factory=FakeClient)
            with closing(sqlite3.connect(cfg.database)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM current_records").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT state FROM raw_responses").fetchone()[0], "rejected")
                self.assertEqual(db.execute("SELECT status FROM checkpoints").fetchone()[0], "failed")


class ReferenceTests(unittest.TestCase):
    def test_official_quantity_catalogue_uses_qtycode(self):
        refs = References(None, None, "synthetic-run")
        refs.loaded["QuantityUnits"] = {"results": [
            {"qtyCode": -1, "qtyAbbr": "N/A"}, {"qtyCode": 8, "qtyAbbr": "kg"},
            {"qtyCode": 3, "qtyAbbr": "1000 kWh"},
        ]}
        refs.units([observation(), observation(qtyUnitCode=-1), observation(qtyUnitCode=3)])
        with self.assertRaises(DataError):
            refs.units([observation(qtyUnitCode=1)])


if __name__ == "__main__":
    unittest.main()

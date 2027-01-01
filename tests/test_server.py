"""Read-only explorer tests with synthetic local SQLite data and no sockets."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from comtrade_intelligence.client import Response
from comtrade_intelligence.normalize import canonical, digest
from comtrade_intelligence.server import ExplorerData, make_handler
from comtrade_intelligence.store import Store


class FakeSocket:
    def __init__(self, request: bytes):
        self.request = request
        self.output = io.BytesIO()

    def makefile(self, *args):
        return io.BytesIO(self.request)

    def sendall(self, data):
        self.output.write(data)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.database = self.root / "test.sqlite3"
        self.store = Store(self.database)
        self.run = self.store.start_run("authenticated", "{}")
        self.pid = self.store.partition("authenticated", "/data/v1/get/C/A/HS", {"period": "2024", "reporterCode": "251,156", "cmdCode": "270900", "partnerCode": "all"})
        self.rows = [self.row(251, 156, 100), self.row(251, 842, 300), self.row(251, 0, 1000),
                     self.row(251, 900, 50), self.row(251, 999, 25), self.row(251, 124, None),
                     self.row(156, 251, 150), self.row(251, 156, 200, flow="X"),
                     self.row(251, 0, 5000, product="27"), self.row(251, 156, 500, product="440111")]
        rid = self.store.raw(self.run, Response("official", b"{}", "2026-01-01T00:00:00Z"), "trade", self.pid)
        self.store.apply(self.pid, self.run, rid, self.rows)
        countries = [
            {"id": 251, "text": "France and Monaco", "reporterCodeIsoAlpha3": "FRA", "isGroup": False},
            {"id": 156, "text": "China", "reporterCodeIsoAlpha3": "CHN", "isGroup": False},
            {"id": 842, "text": "USA", "reporterCodeIsoAlpha3": "USA", "isGroup": False},
            {"id": 124, "text": "Canada", "reporterCodeIsoAlpha3": "CAN", "isGroup": False},
            {"id": 900, "text": "Regional aggregate", "reporterCodeIsoAlpha3": "FRA", "isGroup": True},
        ]
        for name in ("Reporters", "partnerAreas"):
            self.store.reference(name, self.run, Response("official", json.dumps({"results": countries}).encode(), "now"))
        self.static = self.root / "dist"
        self.static.mkdir()
        (self.static / "index.html").write_text("<html>Local explorer</html>")
        (self.root / ".env").write_text("PRIVATE_LOCAL_TEST_ONLY")
        self.geo = self.root / "countries.geojson"
        self.geo.write_text(json.dumps({"features": [{"properties": {"ISO_A3": "FRA", "ADM0_A3": "FRA", "LABEL_X": 2.5, "LABEL_Y": 47}}]}))
        self.data = ExplorerData(self.database, self.geo)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    @staticmethod
    def row(reporter, partner, value, flow="M", product="270900", mode="authenticated"):
        row = {"access_mode": mode, "typeCode": "C", "freqCode": "A", "period": "2024",
               "reporterCode": reporter, "partnerCode": partner, "partner2Code": 0,
               "flowCode": flow, "cmdCode": product, "cmdDesc": "Crude petroleum" if product == "270900" else product,
               "classificationCode": "H6", "customsCode": "C00", "motCode": 0, "mosCode": "0",
               "primaryValue": value}
        row["trade_key"] = digest(canonical([mode, reporter, partner, flow, product]))
        row["record_hash"] = digest(canonical(row))
        return row

    def request(self, path, method="GET", host="127.0.0.1:8765", origin=None):
        raw = f"{method} {path} HTTP/1.0\r\nHost: {host}\r\n"
        if origin:
            raw += f"Origin: {origin}\r\n"
        sock = FakeSocket((raw + "\r\n").encode())
        make_handler(self.database, self.static, self.geo)(sock, ("127.0.0.1", 1234), SimpleNamespace(server_port=8765))
        headers, body = sock.output.getvalue().split(b"\r\n\r\n", 1)
        return int(headers.split(b" ")[1]), headers, body

    def test_meta_uses_real_energy_detail_records_and_official_names(self):
        meta = self.data.meta()
        self.assertEqual(meta["years"], ["2024"])
        self.assertEqual(meta["products"], [{"code": "270900", "label": "Crude petroleum"}])
        self.assertEqual(meta["counts"], {"records": 8, "bilateral_records": 7})
        self.assertEqual(meta["coverage"]["state"], "smoke_test")
        self.assertFalse(meta["coverage"]["all_verified"])
        france = next(r for r in meta["reporters"] if r["code"] == 251)
        self.assertEqual((france["name"], france["iso"], france["lat"], france["lon"]), ("France and Monaco", "FRA", 47, 2.5))

    def test_import_direction_world_separation_missingness_and_unmapped_groups(self):
        view = self.data.view("2024", "270900", "M", 251)
        self.assertEqual({(r["source"], r["target"]) for r in view["links"]}, {(156, 251), (842, 251)})
        self.assertEqual(view["world_totals"][0]["value"], 1000)
        self.assertNotIn(0, [r["code"] for r in view["nodes"]])
        self.assertNotIn(900, [r["code"] for r in view["nodes"]])
        self.assertEqual(view["stats"]["records"], 5)
        self.assertEqual(view["stats"]["total_value_usd"], 475)
        self.assertEqual(view["stats"]["visible_value_usd"], 400)
        self.assertEqual(view["stats"]["missing_values"], 1)
        self.assertEqual(view["stats"]["unmapped_records"], 2)
        self.assertEqual(view["top_partners"][0]["code"], 842)
        self.assertAlmostEqual(view["top_partners"][0]["share"], 300 / 475)
        self.assertTrue(view["notices"])

    def test_export_direction_and_single_flow_are_explicit(self):
        view = self.data.view("2024", "270900", "X", "251")
        self.assertEqual(view["links"], [{"source": 251, "target": 156, "value": 200,
                                          "reporter": 251, "partner": 156, "flow": "X"}])
        self.assertEqual(view["stats"]["total_value_usd"], 200)

    def test_link_cap_keeps_full_observed_denominator_and_capped_notice(self):
        view = self.data.view("2024", "270900", "M", "all", limit=1)
        self.assertEqual(len(view["links"]), 1)
        self.assertEqual(view["stats"]["total_value_usd"], 625)
        self.assertEqual(view["stats"]["visible_value_usd"], 300)
        self.assertEqual(view["stats"]["records"], 6)
        self.assertTrue(view["stats"]["capped"])
        self.assertEqual(view["stats"]["available_links"], 3)

    def test_preview_records_are_never_added_to_authenticated_data(self):
        pid = self.store.partition("preview", "/public/v1/preview/C/A/HS", {"cmdCode": "270900"})
        rid = self.store.raw(self.run, Response("official", b"{}", "now"), "trade", pid)
        self.store.apply(pid, self.run, rid, [self.row(251, 156, 10000, mode="preview")])
        self.assertEqual(self.data.view("2024", "270900", "M", 251)["stats"]["total_value_usd"], 475)

    def test_matching_energy_scope_isolates_its_members_and_reports_actual_verification(self):
        outside = self.store.partition("authenticated", "/data/v1/get/C/A/HS", {"period": "2024", "reporterCode": 842})
        rid = self.store.raw(self.run, Response("official", b"{}", "now"), "trade", outside)
        self.store.apply(outside, self.run, rid, [self.row(842, 156, 10000)])
        scope_id = self.store.register_scope("energy-world", "Energy world", {
            "chapter": "27", "partners": "all_including_world", "periods": ["2024", "2025"]},
            [(self.pid, "detail")], self.run)
        view = self.data.view("2024", "270900", "M")
        self.assertEqual(view["stats"]["total_value_usd"], 625)
        self.assertEqual(view["coverage"]["scope_id"], scope_id)
        self.assertFalse(view["coverage"]["all_verified"])
        self.assertEqual(view["coverage"]["state"], "partial")
        self.assertIn("2025", self.data.meta()["years"])

    def test_invalid_selection_rejected_without_sql_execution(self):
        for args in (("2024 OR 1=1", "270900", "M", "all"), ("2024", "27", "M", "all"),
                     ("2024", "270900", "M,X", "all"), ("2024", "270900", "M", "251 OR 1=1"),
                     ("2024", "440111", "M", "all")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.data.view(*args)
        with self.assertRaises(ValueError):
            self.data.view("2024", "270900", "M", limit=1001)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM current_records").fetchone()[0], 10)

    def test_missing_selection_has_no_invented_nodes_flows_or_source_publication_claim(self):
        view = self.data.view("2025", "271600", "M")
        self.assertEqual(view["nodes"], [])
        self.assertEqual(view["links"], [])
        self.assertEqual(view["world_totals"], [])
        self.assertFalse(view["coverage"]["all_verified"])
        self.assertTrue(view["notices"])

    def test_http_json_routes_no_store_and_no_remote_origin(self):
        status, headers, body = self.request("/api/meta")
        self.assertEqual(status, 200)
        self.assertIn(b"Cache-Control: no-store", headers)
        self.assertNotIn(b"Access-Control-Allow-Origin", headers)
        self.assertEqual(json.loads(body)["counts"]["records"], 8)
        self.assertEqual(self.request("/api/health")[0], 200)
        self.assertEqual(self.request("/api/meta", origin="https://external.example")[0], 403)
        self.assertEqual(self.request("/api/meta", host="external.example:8765")[0], 403)
        self.assertEqual(self.request("/api/meta", method="POST")[0], 405)
        self.assertEqual(self.request("/api/view?year=2024&product=270900&flow=M&flow=X")[0], 400)
        self.assertEqual(self.request("/api/view?year=2024&product=270900&flow=M&reporter=251")[0], 200)

    def test_static_serving_denies_traversal_private_paths_and_symlink_escape(self):
        self.assertEqual(self.request("/")[0], 200)
        for path in ("/../.env", "/%2e%2e/.env", "/.git/config", "/data/test.sqlite3", "/%5c..%5c.env"):
            with self.subTest(path=path):
                status, _, body = self.request(path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"PRIVATE_LOCAL_TEST_ONLY", body)
        (self.static / "leak.txt").symlink_to(self.root / ".env")
        self.assertEqual(self.request("/leak.txt")[0], 404)
        (self.static / "index.html").unlink()
        (self.static / "index.html").symlink_to(self.root / ".env")
        self.assertEqual(self.request("/")[0], 404)

    def test_read_only_connection_and_head_response(self):
        db = self.data.connect()
        try:
            with self.assertRaises(Exception) as raised:
                db.execute("DELETE FROM current_records")
            self.assertIn("readonly", str(raised.exception).lower())
        finally:
            db.close()
        status, _, body = self.request("/api/meta", method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")


if __name__ == "__main__":
    unittest.main()

"""Independent count and wildcard semantics, using synthetic local responses only."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from comtrade_intelligence.client import Response
from comtrade_intelligence.config import ApiConfig
from comtrade_intelligence.normalize import DataError, TruncationError, normalize
from comtrade_intelligence.pipeline import collect_partition
from comtrade_intelligence.selection import Selection
from comtrade_intelligence.store import Store
from test_pipeline import observation, body


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "db.sqlite3")
        self.run = self.store.start_run("authenticated", "{}")
        self.selection = Selection("HS", "A", "2023", (251,), ("270900",), ("M",), None, "H6")
        self.pid = self.store.partition("authenticated", self.selection.path("authenticated"), self.selection.params("authenticated", 500))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def client(self, count, data):
        client = Mock()
        client.get.side_effect = [Response("official/count", json.dumps({"count": count, "data": {}, "error": ""}).encode(), "now"),
                                  Response("official/data", data, "later")]
        return client

    def test_count_mismatch_preserves_old_snapshot_and_marks_failure(self):
        refs = Mock()
        collect_partition(self.selection, ApiConfig(), "authenticated", self.store,
                          self.client(1, body()), refs, self.run, self.pid)
        with self.assertRaises(DataError):
            collect_partition(self.selection, ApiConfig(), "authenticated", self.store,
                              self.client(2, body()), refs, self.run, self.pid)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM current_records").fetchone()[0], 1)
        self.assertFalse(self.store.completed(self.pid, require_verified=True))

    def test_oversized_count_never_downloads_trade_rows(self):
        client = self.client(500, body())
        with self.assertRaises(TruncationError):
            collect_partition(self.selection, ApiConfig(), "authenticated", self.store, client, Mock(), self.run, self.pid)
        self.assertEqual(client.get.call_count, 1)
        params = client.get.call_args.args[1]
        self.assertNotIn("maxRecords", params)
        self.assertNotIn("includeDesc", params)

    def test_all_partners_includes_world_but_checks_country_and_revision(self):
        self.assertNotIn("partnerCode", self.selection.params("authenticated", 500))
        rows = normalize(body([observation(), observation(partnerCode=156)]), self.selection, "authenticated", 500)
        self.assertEqual({r["partnerCode"] for r in rows}, {0, 156})
        self.assertNotEqual(rows[0]["trade_key"], rows[1]["trade_key"])
        for bad in [observation(reporterCode=842), observation(classificationCode="H5")]:
            with self.assertRaises(DataError):
                normalize(body([bad]), self.selection, "authenticated", 500)


if __name__ == "__main__":
    unittest.main()

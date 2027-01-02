import json
import sqlite3
import unittest

from comtrade_intelligence.italy import SCHEMA, archive, compare, flag_events, latest


class ItalyTests(unittest.TestCase):
    def test_revisions_dst_and_missingness(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        row = dict(pointKey="ITP-00074", operatorKey="IT-TSO-0001", directionKey="entry",
                   indicator="Physical Flow", unit="kWh/d", periodType="day",
                   periodFrom="2026-10-24T06:00:00+02:00", periodTo="2026-10-25T06:00:00+01:00",
                   lastUpdateDateTime="2026-10-25T08:00:00+01:00", flowStatus="Provisional",
                   value=0, isNA=None)
        meta = dict(count=1, limit=5000, offset=0, query={"periodType": "day"})
        def save():
            archive(db, json.dumps(dict(meta=meta, operationaldatas=[row])).encode(), "test",
                    "2026-10-27T00:00:00+00:00")
        save()
        save()
        self.assertEqual(latest(db)[0]["gwh"], 0)
        row.update(value=3000000, lastUpdateDateTime="2026-10-26T08:00:00+01:00")
        save()
        self.assertEqual(latest(db)[0]["gwh"], 3)
        self.assertEqual(db.execute("SELECT count(*) FROM readings").fetchone()[0], 2)
        row.update(isNA=1, lastUpdateDateTime="2026-10-27T08:00:00+01:00")
        save()
        self.assertIsNone(latest(db)[0]["gwh"])
        meta["count"] = 2
        with self.assertRaises(ValueError):
            save()

    def test_missing_and_offset_and_persistence(self):
        def scenario(values):
            return compare([dict(expected=100, actual=v) for v in values])
        offset = scenario([20, 180, 100])
        self.assertEqual(offset["state"], "Change offset")
        self.assertEqual(offset["gap"], 0)
        short = scenario([20, 150, 100])
        self.assertEqual(short["gap"], 30)
        self.assertEqual(short["offset"], 50)
        missing = scenario([20, None, 100])
        self.assertIsNone(missing["gap"])
        hours = [short.copy(), missing, short.copy(), short.copy(), scenario([100]*3)]
        flag_events(hours, False)
        self.assertEqual([h["state"] for h in hours],
                         ["Watch", "Data delayed", "Watch", "Investigate", "Resolved"])
        flag_events(hours, True)
        self.assertEqual(hours[-1]["state"], "Data delayed")

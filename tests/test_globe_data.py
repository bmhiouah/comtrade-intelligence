"""Readability transformations must preserve the meaning of observed trade."""

import json
import unittest

from comtrade_intelligence.client import Response
from comtrade_intelligence.globe_data import EU27, FAMILIES, energy_family, globe_view
import test_server as fixtures


class GlobeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ServerTests("test_meta_uses_real_energy_detail_records_and_official_names")
        self.fixture.setUp()

    def tearDown(self):
        self.fixture.tearDown()

    def test_eu_aggregation_world_and_unknown_areas_are_separate(self):
        result = globe_view(self.fixture.data, "2024")
        self.assertEqual(result["stats"]["total_value_usd"], 550)
        self.assertEqual(result["stats"]["visible_value_usd"], 550)
        self.assertEqual(result["stats"]["omitted_area_records"], 2)
        self.assertEqual(result["stats"]["missing_values"], 1)
        self.assertEqual(result["world_totals"][0]["value"], 1000)
        self.assertIn("EU27", [n["code"] for n in result["nodes"]])
        self.assertNotIn(251, [n["code"] for n in result["nodes"]])
        self.assertEqual(len(EU27), 27)
        self.assertNotIn("GBR", EU27)

    def test_intra_eu_trade_is_excluded_only_in_grouped_view(self):
        f = self.fixture
        for name in ("Reporters", "partnerAreas"):
            rows = f.data._reference(f.store.db, name)
            rows.append({"id": 276, "text": "Germany", "reporterCodeIsoAlpha3": "DEU", "isGroup": False})
            f.store.reference(name, f.run, Response("official", json.dumps({"results": rows}).encode(), "now"))
        pid = f.store.partition("authenticated", "/data/v1/get/C/A/HS", {"extra": "intra-eu"})
        rid = f.store.raw(f.run, Response("official", b"{}", "now"), "trade", pid)
        f.store.apply(pid, f.run, rid, [f.row(251, 276, 75), f.row(276, 251, 120)])
        grouped = globe_view(f.data, "2024")
        countries = globe_view(f.data, "2024", grouping="countries", focus="EU27")
        self.assertEqual(grouped["stats"]["internal_group_value_usd"], 195)
        self.assertEqual(grouped["stats"]["total_value_usd"], 550)
        self.assertEqual(countries["stats"]["total_value_usd"], 745)
        self.assertTrue(all(l["source"] != l["target"] for l in grouped["links"]))

    def test_family_slicer_and_single_reported_flow_do_not_add_mirrors(self):
        crude = globe_view(self.fixture.data, "2024", ["crude"])
        self.assertEqual(crude["stats"]["total_value_usd"], 550)
        self.assertEqual(globe_view(self.fixture.data, "2024", ["gas"])["links"], [])
        self.assertEqual(globe_view(self.fixture.data, "2024", [])["stats"]["records"], 0)
        exports = globe_view(self.fixture.data, "2024", ["crude"], flow="X")
        self.assertEqual(exports["stats"]["total_value_usd"], 200)
        self.assertEqual(exports["links"][0]["source"], "EU27")

    def test_families_cover_each_chapter_heading_once(self):
        for heading in range(2701, 2717):
            code = str(heading) + "00"
            matching = [f for f in FAMILIES if code.startswith(f["prefixes"])]
            self.assertEqual(len(matching), 1)
            self.assertEqual(energy_family(code), matching[0]["id"])
        self.assertIsNone(energy_family("440111"))

    def test_focus_and_validation(self):
        focused = globe_view(self.fixture.data, "2024", focus="842")
        self.assertEqual(focused["stats"]["total_value_usd"], 300)
        self.assertEqual(focused["stats"]["visible_share"], 1)
        for params in [{"families": ["unknown"]}, {"limit": 0}, {"flow": "MX"}, {"grouping": "fake"}]:
            with self.assertRaises(ValueError):
                globe_view(self.fixture.data, "2024", **params)

    def test_route_limit_preserves_the_uncapped_value_denominator(self):
        f = self.fixture
        for name in ("Reporters", "partnerAreas"):
            rows = f.data._reference(f.store.db, name)
            rows.extend({"id": code, "text": label, "reporterCodeIsoAlpha3": iso, "isGroup": False}
                        for code, label, iso in [(392, "Japan", "JPN"), (356, "India", "IND"), (76, "Brazil", "BRA")])
            f.store.reference(name, f.run, Response("official", json.dumps({"results": rows}).encode(), "now"))
        pid = f.store.partition("authenticated", "/data/v1/get/C/A/HS", {"extra": "top-route-test"})
        rid = f.store.raw(f.run, Response("official", b"{}", "now"), "trade", pid)
        f.store.apply(pid, f.run, rid, [f.row(251, 392, 200), f.row(251, 356, 1000), f.row(251, 76, 1100)])
        result = globe_view(f.data, "2024", limit=5)
        self.assertEqual(result["stats"]["total_routes"], 6)
        self.assertEqual(result["stats"]["visible_routes"], 5)
        self.assertEqual(result["stats"]["total_value_usd"], 2850)
        self.assertEqual(result["stats"]["visible_value_usd"], 2750)
        self.assertAlmostEqual(result["stats"]["visible_share"], 2750 / 2850)
        pinned = globe_view(f.data, "2024", limit=5, pin="156:EU27")
        self.assertEqual(pinned["stats"]["total_value_usd"], 2850)
        self.assertEqual(pinned["links"][-1]["reverse_value"], 150)
        self.assertTrue(pinned["links"][-1]["outside_limit"])
        inbound = globe_view(f.data, "2024", focus="EU27", direction="incoming")
        self.assertTrue(all(link["target"] == "EU27" for link in inbound["links"]))


if __name__ == "__main__":
    unittest.main()

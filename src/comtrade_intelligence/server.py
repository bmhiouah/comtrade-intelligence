"""Read-only localhost explorer for real, scoped UN Comtrade observations."""

from __future__ import annotations

import json
import logging
import math
import mimetypes
import re
import sqlite3
import urllib.parse
from collections import defaultdict
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .coverage import read_snapshot, report_scope

PROJECT = Path(__file__).resolve().parents[2]
log = logging.getLogger(__name__)
# Used only where the geographic asset is unavailable. These are country label
# positions, never inferred trade observations or aggregate-region positions.
FALLBACK_COORDINATES = {
    "FRA": (46.6, 2.2), "USA": (38.0, -97.0), "CHN": (35.0, 105.0),
    "DEU": (51.0, 10.0), "GBR": (55.0, -3.0), "RUS": (61.0, 105.0),
    "CAN": (56.0, -106.0), "SAU": (24.0, 45.0), "QAT": (25.3, 51.2),
    "DZA": (28.0, 3.0), "NOR": (61.0, 8.0), "BRA": (-10.0, -52.0),
    "IND": (22.0, 79.0), "JPN": (36.0, 138.0), "AUS": (-25.0, 134.0),
    "SGP": (1.35, 103.82), "HKG": (22.3, 114.2),
}


def _table(db: sqlite3.Connection, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


def _coordinates(path: Path) -> dict[str, tuple[float, float]]:
    result = dict(FALLBACK_COORDINATES)
    if not path.is_file():
        return result
    try:
        features = json.loads(path.read_text(encoding="utf-8")).get("features", [])
        for feature in features:
            props = feature.get("properties", {})
            lat, lon = props.get("LABEL_Y"), props.get("LABEL_X")
            if (type(lat) not in {int, float} or type(lon) not in {int, float}
                    or not math.isfinite(lat) or not math.isfinite(lon)
                    or not -90 <= lat <= 90 or not -180 <= lon <= 180):
                continue
            for field in ("ISO_A3", "ADM0_A3"):
                iso = props.get(field)
                if isinstance(iso, str) and re.fullmatch(r"[A-Z]{3}", iso):
                    result[iso] = (lat, lon)
    except (OSError, ValueError, TypeError, AttributeError):
        log.warning("Fond géographique indisponible; seules les positions de secours connues sont utilisées")
    return result


class ExplorerData:
    """One read-only connection per request; no credentials or ingestion access."""

    def __init__(self, database: Path, geojson_path: Path | None = None):
        self.database = Path(database).resolve()
        self.coordinates = _coordinates(Path(geojson_path) if geojson_path else PROJECT / "web/public/countries.geojson")

    def connect(self) -> sqlite3.Connection:
        if not self.database.is_file():
            raise FileNotFoundError("Base locale absente")
        db = sqlite3.connect(self.database.as_uri() + "?mode=ro", uri=True, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        return db

    @staticmethod
    def _reference(db: sqlite3.Connection, name: str) -> list[dict]:
        if not _table(db, "reference_snapshots"):
            return []
        row = db.execute("""SELECT r.body FROM reference_snapshots s
            JOIN raw_responses r ON r.id=s.response_id
            WHERE s.name=? AND r.state='accepted' ORDER BY r.id DESC LIMIT 1""", (name,)).fetchone()
        if row is None:
            return []
        payload = json.loads(row[0])
        return payload.get("results", [])

    def _countries(self, db: sqlite3.Connection) -> dict[int, dict]:
        result = {}
        # Reporter definitions take precedence where the statistical territory
        # differs from a partner-area label, e.g. France including Monaco.
        for reference in ("partnerAreas", "Reporters"):
            for row in self._reference(db, reference):
                try:
                    code = int(row["id"])
                except (KeyError, ValueError, TypeError):
                    continue
                if code <= 0:
                    continue
                iso = row.get("reporterCodeIsoAlpha3", row.get("PartnerCodeIsoAlpha3", ""))
                iso = iso if isinstance(iso, str) and re.fullmatch(r"[A-Z]{3}", iso) else None
                is_group = row.get("isGroup") is True
                position = self.coordinates.get(iso) if not is_group else None
                result[code] = {"code": code, "name": row.get("text") or str(code),
                                "iso": iso, "is_group": is_group,
                                "lat": position[0] if position else None,
                                "lon": position[1] if position else None,
                                "mapped": position is not None and not is_group}
        return result

    @staticmethod
    def _scopes(db: sqlite3.Connection) -> dict[str, str]:
        """Prefer verified annual batches over new, incomplete imports."""
        available = {}
        if not _table(db, "scopes"):
            return available
        if _table(db, "published_scopes"):
            for sid, summary in db.execute("SELECT scope_id,summary FROM published_scopes ORDER BY published_at DESC"):
                for year in json.loads(summary)["periods"]:
                    available.setdefault(str(year), sid)
        for row in db.execute("SELECT id,plan_json FROM scopes ORDER BY updated_at DESC,id DESC"):
            if row[0] in available.values():
                continue
            plan = json.loads(row[1])
            if str(plan.get("chapter")) != "27" or plan.get("partners") not in ("all", "all_including_world"):
                continue
            if plan.get("requires_source_check") and not plan.get("source_revision_verified"):
                continue
            if plan.get("requires_source_check") and not report_scope(db, row[0])["all_verified"]:
                continue
            for period in plan.get("periods", []):
                available.setdefault(str(period), row[0])
        return available

    @staticmethod
    def _scope(db: sqlite3.Connection, year: str | None = None) -> str | None:
        scopes = ExplorerData._scopes(db)
        return scopes.get(year if year else max(scopes, default=""))

    @staticmethod
    def _coverage(db: sqlite3.Connection, scope_id: str | None) -> dict:
        if scope_id is None:
            return {"state": "smoke_test", "all_verified": False, "scope_id": None,
                    "note": "Initial verification sample with limited coverage."}
        snapshot = ExplorerData._publication(db, scope_id)
        report = snapshot or report_scope(db, scope_id)
        verified = report["counts"]["verified_nonempty"] + report["counts"]["verified_empty"]
        state = ("verified" if report["all_verified"] else "collecting" if report["counts"]["running"]
                 else "partial" if verified or report["current_rows"] else "not_collected")
        fields = ("scope_id", "name", "all_verified", "counts", "role_counts", "partition_count",
                  "current_rows", "expected_rows", "observed_rows", "source_gap_count",
                  "all_source_available", "unknown_source_count", "missing_plan_dataset_count",
                  "requires_source_check", "source_revision_verified")
        return {key: report[key] for key in fields} | {
            "published_at": report.get("published_at"),
            "annual": report.get("annual", {}),
            "controls": report.get("controls", {}),
            "state": state, "verified_partitions": verified,
            "progress": verified / report["partition_count"] if report["partition_count"] else 0,
            "dataset_states": report["dataset_states"],
            "note": "Coverage of available annual HS data."}

    @staticmethod
    def _publication(db, scope_id):
        if scope_id and _table(db, "published_scopes"):
            row = db.execute("SELECT summary FROM published_scopes WHERE scope_id=?", (scope_id,)).fetchone()
            if row:
                return json.loads(row[0])
        return None

    @staticmethod
    def _source(db, scope_id):
        return "published_trades" if ExplorerData._publication(db, scope_id) else "current_trades"

    @staticmethod
    def _selection_sql(db: sqlite3.Connection, scope_id: str | None) -> tuple[str, list]:
        conditions = ["frequency='A'", "length(product_code)=6", "product_code NOT GLOB '*[^0-9]*'",
                      "product_code LIKE '27%'", "flow IN ('M','X')"]
        params = []
        if scope_id is not None:
            if ExplorerData._publication(db, scope_id):
                conditions.append("scope_id=?")
                params.append(scope_id)
            conditions.append("partition_id IN (SELECT partition_id FROM scope_members WHERE scope_id=? AND role='detail')")
            params.append(scope_id)
        else:
            # Preview and authenticated records are separate versions. Prefer
            # authenticated observations rather than adding their mirror copies.
            mode = "authenticated" if db.execute("SELECT 1 FROM current_trades WHERE access_mode='authenticated' LIMIT 1").fetchone() else "preview"
            conditions.append("access_mode=?")
            params.append(mode)
        return " AND ".join(conditions), params

    def meta(self) -> dict:
        with closing(self.connect()) as db, read_snapshot(db):
            countries = self._countries(db)
            scopes = self._scopes(db)
            scope_id = scopes.get(max(scopes, default=""))
            where, params = self._selection_sql(db, scope_id)
            counts = db.execute(f"SELECT count(*),sum(CASE WHEN partner_code<>0 THEN 1 ELSE 0 END) FROM {self._source(db, scope_id)} WHERE {where}", params).fetchone()
            years = {str(row[0]) for row in db.execute("SELECT DISTINCT period FROM current_trades WHERE frequency='A'") if re.fullmatch(r"\d{4}", str(row[0]))}
            products = {row[0]: row[1] or row[0] for row in db.execute(
                f"SELECT product_code,max(json_extract(record_json,'$.cmdDesc')) FROM {self._source(db, scope_id)} WHERE {where} GROUP BY product_code", params)}
            if scopes:
                years = set(scopes)
            for sid in set(scopes.values()):
                plan = json.loads(db.execute("SELECT plan_json FROM scopes WHERE id=?", (sid,)).fetchone()[0])
                for catalogue in plan.get("product_catalogue", {}).values():
                    for product in catalogue:
                        products[product["code"]] = product.get("description") or product["code"]
            if not products:
                for row in self._reference(db, "HS"):
                    code = str(row.get("id", ""))
                    if re.fullmatch(r"27\d{4}", code):
                        products[code] = row.get("text", code)
            jobs = []
            if _table(db, "scopes"):
                for sid, name, info in db.execute("SELECT id,name,plan_json FROM scopes ORDER BY updated_at DESC"):
                    plan = json.loads(info)
                    if plan.get("scope_kind") != "energy_global":
                        continue
                    report = report_scope(db, sid)
                    jobs.append({"name": name, "periods": plan["periods"], "verified": report["all_verified"],
                                 "batches": report["partition_count"],
                                 "completed": report["counts"]["verified_nonempty"] + report["counts"]["verified_empty"],
                                 "failed": report["counts"]["failed"]})
            return {"jobs": jobs, "years": sorted(years), "products": [{"code": code, "label": label} for code, label in sorted(products.items())],
                    "reporters": sorted(countries.values(), key=lambda row: row["name"]),
                    "counts": {"records": counts[0], "bilateral_records": counts[1] or 0},
                    "coverage": self._coverage(db, scope_id),
                    "default_year": "2024" if "2024" in years else max(years, default="2024")}

    def view(self, year: str, product: str, flow: str, reporter: str | int = "all", limit: int = 1000) -> dict:
        year, product, flow = str(year), str(product), str(flow)
        if not re.fullmatch(r"\d{4}", year) or not 1962 <= int(year) <= 2100:
            raise ValueError("Année invalide")
        if not re.fullmatch(r"27\d{4}", product):
            raise ValueError("Produit énergétique HS6 invalide")
        if flow not in {"M", "X"}:
            raise ValueError("Flux M ou X requis")
        if str(reporter) != "all" and (not re.fullmatch(r"[1-9]\d{0,5}", str(reporter))):
            raise ValueError("Déclarant invalide")
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Plafond de liens invalide")
        selected_reporter = "all" if str(reporter) == "all" else int(reporter)
        with closing(self.connect()) as db, read_snapshot(db):
            countries = self._countries(db)
            scope_id = self._scope(db, year)
            if scope_id is None and self._scopes(db):
                raise ValueError("Year unavailable")
            where, params = self._selection_sql(db, scope_id)
            where += " AND period=? AND product_code=? AND flow=?"
            params += [year, product, flow]
            if selected_reporter != "all":
                where += " AND reporter_code=?"
                params.append(selected_reporter)
            rows = list(db.execute(f"SELECT reporter_code,partner_code,primary_value_usd,classification,fetched_at FROM {self._source(db, scope_id)} WHERE {where}", params))
            aggregate_areas = [r for r in rows if r[1] != 0 and (countries.get(r[0], {}).get("is_group") or countries.get(r[1], {}).get("is_group"))]
            bilateral = [r for r in rows if r[1] != 0 and r not in aggregate_areas]
            world = [{"reporter": r[0], "partner": 0, "flow": flow, "value": r[2],
                      "classification": r[3], "fetched_at": r[4]} for r in rows if r[1] == 0]
            total = sum(r[2] for r in bilateral if r[2] is not None)
            mapped = []
            unmapped = missing = 0
            partner_values = defaultdict(float)
            for r in bilateral:
                reporting, partner, value = r[:3]
                if value is None:
                    missing += 1
                else:
                    partner_values[partner if selected_reporter != "all" else reporting] += value
                source, target = (partner, reporting) if flow == "M" else (reporting, partner)
                if not countries.get(source, {}).get("mapped") or not countries.get(target, {}).get("mapped"):
                    unmapped += 1
                    continue
                if value is not None and value > 0:
                    mapped.append({"source": source, "target": target, "value": value,
                                   "reporter": reporting, "partner": partner, "flow": flow})
            mapped.sort(key=lambda r: (-r["value"], r["reporter"], r["partner"]))
            links = mapped[:limit]
            node_codes = {code for link in links for code in (link["source"], link["target"])}
            top = [{"code": code, "name": countries.get(code, {}).get("name", str(code)),
                    "value": value, "share": value / total if total else None}
                   for code, value in sorted(partner_values.items(), key=lambda pair: (-pair[1], pair[0]))[:15]]
            notices = []
            if aggregate_areas:
                notices.append(f"{len(aggregate_areas)} geographic aggregates excluded from metrics to avoid double counting.")
            if not bilateral:
                notices.append("No bilateral observations for this selection.")
            if unmapped:
                notices.append(f"{unmapped} unmapped records included in statistics.")
            if len(mapped) > limit:
                notices.append(f"Showing the top {limit} links by value. Statistics cover all selected observations.")
            return {"nodes": [countries[code] for code in sorted(node_codes)], "links": links,
                    "world_totals": world, "top_partners": top,
                    "selection": {"year": year, "product": product, "flow": flow, "reporter": selected_reporter},
                    "coverage": self._coverage(db, scope_id), "notices": notices,
                    "stats": {"records": len(bilateral), "world_records": len(world),
                              "total_value_usd": total, "visible_value_usd": sum(r["value"] for r in links),
                              "missing_values": missing, "unmapped_records": unmapped,
                              "available_links": len(mapped), "visible_links": len(links),
                              "capped": len(mapped) > limit,
                              "share_denominator": "Observed bilateral value excluding World totals. Coverage may be partial."}}


def make_handler(database: Path, static_root: Path | None = None,
                 geojson_path: Path | None = None) -> type[BaseHTTPRequestHandler]:
    data = ExplorerData(database, geojson_path)
    assets = Path(static_root).resolve() if static_root else PROJECT / "web/dist"
    assets = assets.resolve()

    class Handler(BaseHTTPRequestHandler):
        server_version = "ComtradeLocal/0.1"

        def log_message(self, format, *args):
            # Request query strings and arbitrary client text never enter logs.
            log.info("Requête locale: HTTP %s", args[1] if len(args) > 1 else "terminée")

        def _reply(self, status: int, body: bytes, content_type: str, head: bool = False):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.end_headers()
            if not head:
                self.wfile.write(body)

        def _json(self, status: int, payload: dict, head: bool = False):
            self._reply(status, json.dumps(payload, ensure_ascii=False, allow_nan=False).encode(), "application/json; charset=utf-8", head)

        def _local(self) -> bool:
            port = self.server.server_port
            allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            return host in allowed and (origin is None or origin in {"http://" + value for value in allowed})

        def do_HEAD(self):
            self._get(True)

        def do_GET(self):
            self._get(False)

        def do_POST(self):
            self._json(405, {"error": "Read-only service"})

        do_PUT = do_POST
        do_PATCH = do_POST
        do_DELETE = do_POST

        def _get(self, head: bool):
            if not self._local():
                self._json(403, {"error": "Local origin required"}, head)
                return
            parsed = urllib.parse.urlsplit(self.path)
            try:
                if parsed.path == "/api/health":
                    self._json(200, {"status": "ok", "read_only": True, "app": "comtrade-intelligence"}, head)
                elif parsed.path == "/api/exposure":
                    from .exposure import exposure
                    query = urllib.parse.parse_qs(parsed.query)
                    if set(query) != {"reporter", "product", "year"} or any(len(v) != 1 for v in query.values()):
                        raise ValueError("Invalid exposure query")
                    self._json(200, exposure(data, **{k: v[0] for k, v in query.items()}), head)
                elif parsed.path == "/api/italy":
                    from .italy import monitor
                    self._json(200, monitor(data.database.with_name("italy.sqlite3")), head)
                elif parsed.path == "/api/meta":
                    self._json(200, data.meta(), head)
                elif parsed.path == "/api/globe":
                    from .globe_data import globe_view
                    query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                    if set(query) - {"year", "families", "flow", "grouping", "focus", "limit", "direction", "pin"} or any(len(v) != 1 for v in query.values()):
                        raise ValueError("Paramètres inconnus ou répétés")
                    families = query.get("families")
                    families = families[0].split(",") if families and families[0] else ([] if families else None)
                    self._json(200, globe_view(data, query.get("year", [""])[0], families,
                               query.get("flow", ["M"])[0], query.get("grouping", ["eu27"])[0],
                               query.get("focus", ["all"])[0], int(query.get("limit", ["25"])[0]),
                               query.get("direction", ["both"])[0], query.get("pin", [""])[0]), head)
                elif parsed.path == "/api/view":
                    query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                    if set(query) - {"year", "product", "flow", "reporter", "limit"} or any(len(v) != 1 for v in query.values()):
                        raise ValueError("Paramètres inconnus ou répétés")
                    self._json(200, data.view(query.get("year", [""])[0], query.get("product", [""])[0],
                                              query.get("flow", [""])[0], query.get("reporter", ["all"])[0],
                                              int(query.get("limit", ["1000"])[0])), head)
                elif parsed.path.startswith("/api/"):
                    self._json(404, {"error": "Unknown endpoint"}, head)
                else:
                    self._static(parsed.path, head)
            except ValueError:
                self._json(400, {"error": "Invalid selection or parameters"}, head)
            except FileNotFoundError:
                self._json(503, {"error": "Base locale ou interface compilée absente"}, head)
            except (sqlite3.Error, OSError, TypeError, KeyError):
                log.error("Lecture locale indisponible")
                self._json(503, {"error": "Local data unavailable"}, head)

        def _static(self, request_path: str, head: bool):
            decoded = urllib.parse.unquote(request_path)
            parts = Path(decoded).parts
            if ("\0" in decoded or "\\" in decoded or any(part.startswith(".") or part in {"data", ".git"} for part in parts)):
                self._json(404, {"error": "File unavailable"}, head)
                return
            candidate = (assets / decoded.lstrip("/")).resolve()
            if not candidate.is_relative_to(assets) or candidate.is_dir() and decoded != "/":
                self._json(404, {"error": "File unavailable"}, head)
                return
            if decoded == "/":
                candidate = (assets / "index.html").resolve()
            if not candidate.is_relative_to(assets):
                self._json(404, {"error": "File unavailable"}, head)
                return
            if not candidate.is_file():
                self._json(404 if assets.is_dir() else 503, {"error": "Interface or file unavailable"}, head)
                return
            mime = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
            self._reply(200, candidate.read_bytes(), mime, head)

    return Handler


def serve(database: Path, port: int = 8765) -> None:
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Port local invalide")
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(database))
    server.daemon_threads = True
    log.info("Explorateur local: http://127.0.0.1:%d", port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

"""Plan an explicit HS chapter scope from archived official availability.

Planning retrieves reference/availability metadata only. Trade downloads and the
final comparison against these source fingerprints belong to the runner.
"""

from __future__ import annotations

import json
import math
import re
import tomllib
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import ApiConfig, ConfigError
from .normalize import DataError, TruncationError, canonical, digest
from .selection import Selection

REVISIONS = frozenset(f"H{i}" for i in range(7))
AVAILABILITY_PATH = "/public/v1/getDA/C/A/HS"
AVAILABILITY_CAP = 500
CONTINUATION_FIELDS = frozenset({
    "more", "hasmore", "hasnext", "next", "nextlink", "nextpage",
    "nextpagetoken", "continuation", "continuationtoken", "nextcursor",
})
SOURCE_FIELDS = (
    "datasetCode", "typeCode", "freqCode", "period", "reporterCode",
    "classificationCode", "classificationSearchCode", "isOriginalClassification",
    "totalRecords", "datasetChecksum", "firstReleased", "lastReleased",
    "isExtendedFlowCode", "isExtendedPartnerCode", "isExtendedPartner2Code",
    "isExtendedCmdCode", "isExtendedCustomsCode", "isExtendedMotCode",
)


@dataclass(frozen=True)
class EnergyConfig:
    name: str
    database: Path
    periods: tuple[str, ...]
    api: ApiConfig
    reporter_batch_size: int = 5
    chapter: str = "27"

    def snapshot(self) -> str:
        return canonical(asdict(self) | {"database": str(self.database)})


def load_energy_config(path: Path) -> EnergyConfig:
    """Load a bounded, explicit annual/as-reported/all-partner selection."""
    path = Path(path)
    try:
        with path.open("rb") as stream:
            data = tomllib.load(stream)
    except (OSError, tomllib.TOMLDecodeError):
        raise ConfigError("Configuration énergie illisible ou TOML invalide") from None
    allowed = {"scope_kind", "name", "database", "classification", "frequency", "periods",
               "reporters", "partners", "flows", "reporter_batch_size", "chapter", "api"}
    if set(data) - allowed:
        raise ConfigError("Configuration énergie: champs inconnus")
    if (data.get("scope_kind") != "energy_global"
            or data.get("classification") != "HS" or data.get("frequency") != "A"
            or data.get("reporters") != "all" or data.get("partners") != "all"
            or not isinstance(data.get("flows"), list)
            or sorted(data["flows"], key=str) != ["M", "X"]):
        raise ConfigError("Énergie: HS déclaré, fréquence A, tous reporters/partenaires et flux M/X requis")
    name, database = data.get("name"), data.get("database")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError("name: nom non vide requis")
    if not isinstance(database, str) or not database.strip() or "\0" in database:
        raise ConfigError("database: chemin local non vide requis")
    periods = data.get("periods")
    if (not isinstance(periods, list) or not periods
            or any(not isinstance(p, str) or not re.fullmatch(r"\d{4}", p)
                   or not 1962 <= int(p) <= 2100 for p in periods)
            or len(set(periods)) != len(periods)):
        raise ConfigError("periods: années explicites distinctes au format YYYY requises")
    batch_size, chapter = data.get("reporter_batch_size", 5), data.get("chapter", "27")
    if type(batch_size) is not int or not 1 <= batch_size <= 5:
        raise ConfigError("reporter_batch_size: entier entre 1 et 5 requis")
    if not isinstance(chapter, str) or not re.fullmatch(r"\d{2}", chapter) or not 1 <= int(chapter) <= 97:
        raise ConfigError("chapter: chapitre HS standard à deux chiffres requis")
    api_data = data.get("api", {})
    if not isinstance(api_data, dict) or set(api_data) - set(ApiConfig.__dataclass_fields__):
        raise ConfigError("api: champs inconnus ou table invalide")
    api = ApiConfig(**({"mode": "authenticated", "max_records": 100_000,
                        "max_partitions": 1000} | api_data))
    if api.mode != "authenticated":
        raise ConfigError("La collecte mondiale exige api.mode = authenticated")
    for field, low, high in (("max_records", 2, 100_000), ("max_attempts", 1, 8),
                             ("daily_request_budget", 1, 500), ("max_partitions", 1, 1000)):
        value = getattr(api, field)
        if type(value) is not int or not low <= value <= high:
            raise ConfigError(f"api.{field}: entier entre {low} et {high} requis")
    for field in ("min_interval_seconds", "timeout_seconds"):
        value = getattr(api, field)
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ConfigError(f"api.{field}: nombre positif fini requis")
    return EnergyConfig(name.strip(), (path.parent / database).resolve(),
                        tuple(sorted(periods)), api, batch_size, chapter)


def energy_scope_key(cfg: EnergyConfig) -> str:
    """Stable business intent, independent of paths, batching, quotas and labels."""
    return digest(canonical({
        "type": "C", "frequency": "A", "classification": "HS_as_reported",
        "periods": sorted(cfg.periods), "chapter": cfg.chapter,
        "products": "all_official_leaves_by_reported_revision",
        "reporters": "all_available_and_catalogue_gaps",
        "partners": "all_including_world", "flows": ["M", "X"],
        "partner2": 0, "customs": "C00", "transport": 0,
        "control": "chapter_total_separate_from_detail",
    }))


def _integer(value: Any, field: str, *, minimum: int | None = None) -> int:
    if type(value) is int:
        result = value
    elif isinstance(value, str) and re.fullmatch(r"-?\d+", value):
        result = int(value)
    else:
        raise DataError(f"Disponibilité: entier invalide ({field})")
    if minimum is not None and result < minimum:
        raise DataError(f"Disponibilité: entier hors limites ({field})")
    return result


def _dataset(row: Any, period: str | None) -> dict:
    if not isinstance(row, dict):
        raise DataError("Disponibilité: jeu non structuré")
    result = dict(row)
    result["period"] = str(_integer(row.get("period"), "period", minimum=1962))
    if (not re.fullmatch(r"\d{4}", result["period"]) or int(result["period"]) > 2100
            or (period is not None and result["period"] != period)
            or row.get("typeCode") != "C" or row.get("freqCode") != "A"):
        raise DataError("Disponibilité hors de la période ou fréquence demandée")
    if (row.get("classificationCode") not in REVISIONS
            or row.get("classificationSearchCode") != "HS"
            or row.get("isOriginalClassification") is not True):
        raise DataError("Disponibilité: provenance HS déclarée absente ou invalide")
    for field, minimum in (("reporterCode", 1), ("datasetCode", 1), ("totalRecords", 0),
                            ("datasetChecksum", None)):
        result[field] = _integer(row.get(field), field, minimum=minimum)
    for field in ("firstReleased", "lastReleased"):
        value = row.get(field)
        try:
            if not isinstance(value, str) or "T" not in value:
                raise ValueError
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise DataError(f"Disponibilité: date source absente ou invalide ({field})") from None
    for field in SOURCE_FIELDS:
        if field.startswith("isExtended") and field in row and type(row[field]) is not bool:
            raise DataError("Disponibilité: indicateur d’extension invalide")
    return result


def _decode_availability(body: bytes | dict, period: str | None) -> list[dict]:
    try:
        payload = json.loads(body) if isinstance(body, bytes) else body
    except (ValueError, UnicodeError):
        raise DataError("Disponibilité: JSON illisible") from None
    if (not isinstance(payload, dict) or "error" not in payload
            or payload["error"] not in (None, "")):
        raise DataError("Disponibilité: erreur API ou enveloppe invalide")
    for key, value in payload.items():
        if key.replace("_", "").replace("-", "").lower() in CONTINUATION_FIELDS and value:
            raise TruncationError("Disponibilité: continuation non prise en charge")
    rows, count = payload.get("data"), payload.get("count")
    if not isinstance(rows, list) or type(count) is not int or count < 0:
        raise DataError("Disponibilité: champs data/count invalides")
    if count >= AVAILABILITY_CAP or len(rows) >= AVAILABILITY_CAP:
        raise TruncationError("Disponibilité au plafond public: catalogue potentiellement tronqué")
    if count != len(rows):
        raise DataError("Disponibilité: nombre annoncé différent du nombre reçu")
    cleaned = [_dataset(row, period) for row in rows]
    keys = [(row["reporterCode"], row["classificationCode"], row["period"]) for row in cleaned]
    if len(keys) != len(set(keys)):
        raise DataError("Disponibilité: doublon reporter/révision/période")
    return sorted(cleaned, key=lambda row: (row["period"], row["classificationCode"], row["reporterCode"]))


def parse_availability(body: bytes, period: str) -> list[dict]:
    """Validate the public envelope and every dataset before accepting raw data."""
    if not isinstance(period, str) or not re.fullmatch(r"\d{4}", period):
        raise DataError("Disponibilité: période annuelle explicite requise")
    return _decode_availability(body, period)


def availability_fingerprint(payload: bytes | dict | list[dict]) -> str:
    """Hash source identity/revision fields; ignore envelope timing and row order."""
    if isinstance(payload, list):
        rows = _decode_availability({"data": payload, "count": len(payload), "error": ""}, None)
    else:
        rows = _decode_availability(payload, None)
    return digest(canonical([{field: row.get(field) for field in SOURCE_FIELDS} for row in rows]))


def _reference_rows(payload: Any, name: str) -> list[dict]:
    if (not isinstance(payload, dict) or not isinstance(payload.get("results"), list)
            or not payload["results"] or payload.get("more")
            or any(not isinstance(row, dict) for row in payload["results"])):
        raise DataError(f"Référentiel officiel {name} invalide ou incomplet")
    return payload["results"]


def _catalogue(refs: Any, revision: str, chapter: str) -> list[dict]:
    products = []
    seen = set()
    for row in _reference_rows(refs.get(revision), revision):
        code = row.get("id")
        if not isinstance(code, str):
            raise DataError(f"Référentiel {revision}: codes textuels requis")
        if code in seen:
            raise DataError(f"Référentiel {revision}: code produit en double")
        seen.add(code)
        if code.startswith(chapter) and len(code) == 6:
            if (not code.isdigit() or str(row.get("isLeaf")) not in {"1", "True", "true"}
                    or _integer(row.get("aggrlevel"), "aggrlevel") != 6
                    or row.get("parent") != code[:4]
                    or not isinstance(row.get("text"), str) or not row["text"].strip()):
                raise DataError(f"Référentiel {revision}: feuille HS invalide")
            products.append({"code": code, "description": row["text"], "parent": row["parent"],
                             "standard_unit": row.get("standardUnitAbbr")})
    if not products:
        raise DataError(f"Aucune feuille du chapitre {chapter} dans {revision}")
    if chapter not in seen:
        raise DataError(f"Chapitre {chapter} absent du référentiel {revision}")
    return sorted(products, key=lambda row: row["code"])


def _raw_state(store: Any, response_id: int, state: str) -> None:
    with store.db:
        store.db.execute("UPDATE raw_responses SET state=? WHERE id=?", (state, response_id))


def build_energy_plan(cfg: EnergyConfig, store: Any, client: Any, run_id: str,
                      refs: Any) -> tuple[dict, list[Selection]]:
    """Archive annual availability and build disjoint reporter/revision batches."""
    reporters = {}
    for row in _reference_rows(refs.get("Reporters"), "Reporters"):
        code = _integer(row.get("id"), "reporter reference", minimum=0)
        if code == 0:  # World is a partner/analytical aggregate, not a national reporter.
            continue
        if code in reporters:
            raise DataError("Référentiel Reporters: reporter en double")
        reporters[code] = row.get("text")
    if not reporters:
        raise DataError("Référentiel Reporters sans pays déclarant")

    snapshots, coverage, catalogue, selections, warnings = [], [], {}, [], []
    for period in sorted(cfg.periods):
        response = client.get(AVAILABILITY_PATH, {"period": period}, authenticated=False)
        rid = store.raw(run_id, response, "availability")
        try:
            if response.status != 200:
                raise DataError("Disponibilité: réponse HTTP non réussie")
            datasets = parse_availability(response.body, period)
            revisions = sorted({row["classificationCode"] for row in datasets})
            for revision in revisions:
                if revision not in catalogue:
                    catalogue[revision] = _catalogue(refs, revision, cfg.chapter)
            snapshot = {"period": period, "response_id": rid,
                        "fingerprint": availability_fingerprint(datasets),
                        "datasets": datasets}
            _raw_state(store, rid, "accepted")
        except BaseException:
            _raw_state(store, rid, "rejected")
            raise
        snapshots.append(snapshot)
        available = {row["reporterCode"] for row in datasets}
        for row in datasets:
            code = row["reporterCode"]
            known = code in reporters
            coverage.append({"period": period, "reporter_code": code,
                             "reporter_name": reporters.get(code, row.get("reporterDesc")),
                             "classification": row["classificationCode"], "state": "available",
                             "dataset_code": row["datasetCode"],
                             "reporter_in_reference": known,
                             "evidence_response_id": rid, "availability_response_id": rid})
            if not known:
                warnings.append({"period": period, "reporter_code": code,
                                 "code": "available_reporter_absent_from_reference",
                                 "evidence_response_id": rid})
        for code in sorted(reporters.keys() - available):
            coverage.append({"period": period, "reporter_code": code,
                             "reporter_name": reporters[code], "classification": None,
                             "state": "no_dataset_available", "reporter_in_reference": True,
                             "evidence_response_id": rid, "availability_response_id": rid})
        for revision in revisions:
            codes = tuple(sorted(row["reporterCode"] for row in datasets
                                 if row["classificationCode"] == revision))
            products = tuple(row["code"] for row in catalogue[revision])
            for start in range(0, len(codes), cfg.reporter_batch_size):
                batch = codes[start:start + cfg.reporter_batch_size]
                common = dict(classification="HS", frequency="A", period=period,
                              reporters=batch, flows=("M", "X"), partners=None,
                              expected_classification=revision)
                selections.append(Selection(**common, products=products, role="detail"))
                selections.append(Selection(**common, products=(cfg.chapter,), role="control"))
    if len(selections) > cfg.api.max_partitions:
        raise ConfigError("Plan trop grand: augmenter explicitement api.max_partitions")
    requests = 2 * len(selections) + 2 * len(cfg.periods)
    plan = {
        "schema_version": 1, "scope_kind": "energy_global", "scope_key": energy_scope_key(cfg), "name": cfg.name,
        "type": "C", "classification": "HS", "frequency": "A",
        "periods": list(sorted(cfg.periods)), "chapter": cfg.chapter,
        "reporters": "all", "partners": "all_including_world", "flows": ["M", "X"],
        "requires_source_check": True, "source_revision_verified": False,
        "availability_snapshots": snapshots, "product_catalogue": catalogue,
        "dataset_coverage": sorted(coverage, key=lambda x: (x["period"], x["reporter_code"], x["classification"] or "")),
        "warnings": warnings, "selection_count": len(selections),
        "estimate": {"requests": requests, "availability_requests": 2 * len(cfg.periods),
                     "count_and_data_requests": 2 * len(selections),
                     "minimum_duration_seconds": requests * cfg.api.min_interval_seconds,
                     "minimum_budget_days": math.ceil(requests / cfg.api.daily_request_budget),
                     "excludes": ["uncached_reference_requests", "retries", "truncation_splits"],
                     "daily_request_budget": cfg.api.daily_request_budget,
                     "min_interval_seconds": cfg.api.min_interval_seconds},
        "limitations": [
            "no_dataset_available désigne l’absence sur la route HS annuelle interrogée, pas zéro commerce",
            "les totaux Monde et les partenaires bilatéraux ne se somment pas ensemble",
            "les contrôles de chapitre restent séparés des feuilles HS et ne sont pas additionnés au détail",
            "les secrets, la base locale et les limites API ne définissent pas l’identité du périmètre",
        ],
    }
    return plan, selections

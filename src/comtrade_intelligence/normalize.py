"""Validate the complete response before changing any clean observations."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from .config import Partition
from .selection import Selection


class DataError(ValueError):
    pass


class TruncationError(DataError):
    pass


KEY_FIELDS = ("typeCode", "freqCode", "period", "reporterCode", "flowCode",
              "partnerCode", "partner2Code", "classificationCode", "cmdCode",
              "customsCode", "motCode", "mosCode")
FLAGS = ("isOriginalClassification", "isQtyEstimated", "isAltQtyEstimated",
         "isNetWgtEstimated", "isGrossWgtEstimated", "isReported", "isAggregate", "isLeaf")
MEASURES = ("primaryValue", "cifvalue", "fobvalue", "netWgt", "grossWgt", "qty", "altQty")
MISSING_UNIT_CODES = {-1}  # official QuantityUnits: N/A, not specified or no quantity


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value: bytes | str) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def _number(value: Any, field: str) -> int | float | None:
    if value is None:
        return None
    if type(value) not in {int, float} or not math.isfinite(value) or value < 0:
        raise DataError(f"Mesure invalide: {field}")
    return value


def _int(value: Any, field: str) -> int:
    if type(value) is int:
        return value
    if isinstance(value, str) and value.lstrip("-").isdigit():
        return int(value)
    raise DataError(f"Code entier absent ou invalide: {field}")


def envelope(body: bytes) -> dict:
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeError):
        raise DataError("Réponse JSON illisible") from None
    if not isinstance(payload, dict) or payload.get("error") not in (None, ""):
        raise DataError("L’API a renvoyé une erreur ou une enveloppe invalide")
    for key in ("more", "hasMore", "isTruncated", "truncated"):
        if payload.get(key) not in (None, False):
            raise TruncationError("L’API signale une réponse partielle; découper la sélection")
    for key in ("next", "nextLink", "nextPage", "nextCursor"):
        if payload.get(key):
            raise TruncationError("L’API signale une continuation non prise en charge")
    return payload


def expected_count(body: bytes) -> int:
    payload = envelope(body)
    count = payload.get("count")
    # countOnly has a different schema: data is a defaults object, not trade rows.
    if type(count) is not int or count < 0 or not isinstance(payload.get("data"), dict):
        raise DataError("Comptage indépendant invalide ou countOnly ignoré par le serveur")
    return count


def normalize(body: bytes, partition: Partition | Selection, mode: str, cap: int) -> list[dict]:
    payload = envelope(body)
    rows = payload.get("data")
    count = payload.get("count")
    if not isinstance(rows, list) or type(count) is not int or count < 0:
        raise DataError("Champs data/count absents ou invalides")
    if len(rows) >= cap or count >= cap or count > len(rows):
        raise TruncationError("Réponse potentiellement tronquée: partition minimale déjà atteinte; aucune écriture propre")
    if count != len(rows):
        raise DataError("Le nombre annoncé diffère du nombre de lignes reçues")
    clean, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            raise DataError("Observation non structurée")
        r = dict(row)
        for field in KEY_FIELDS:
            if r.get(field) is None:
                raise DataError(f"Dimension requise absente: {field}")
        for field in ["reporterCode", "partnerCode", "partner2Code", "motCode"]:
            r[field] = _int(r[field], field)
        for field in ["period", "cmdCode", "mosCode", "customsCode"]:
            r[field] = str(r[field])
        if isinstance(partition, Selection):
            matches = partition.matches(r)
        else:
            expected = dict(typeCode="C", freqCode=partition.frequency, period=partition.period,
                            reporterCode=partition.reporter, partnerCode=partition.partner,
                            flowCode=partition.flow, cmdCode=partition.product,
                            partner2Code=0, customsCode="C00", motCode=0, mosCode="0")
            matches = all(r[k] == v for k, v in expected.items())
        if not matches:
            raise DataError("L’API a renvoyé une observation hors des filtres demandés")
        if r["classificationCode"] not in {"H0", "H1", "H2", "H3", "H4", "H5", "H6"}:
            raise DataError("Révision HS effective inconnue")
        if partition.classification != "HS" and r["classificationCode"] != partition.classification:
            raise DataError("Révision HS différente de celle demandée")
        for field in FLAGS:
            if r.get(field) is not None and type(r[field]) is not bool:
                raise DataError(f"Indicateur booléen invalide: {field}")
        for field in MEASURES:
            r[field] = _number(r.get(field), field)
        for field in ["qtyUnitCode", "altQtyUnitCode"]:
            if r.get(field) is not None:
                r[field] = _int(r[field], field)
        r["qty_missing_unit"] = r.get("qtyUnitCode") in MISSING_UNIT_CODES or r.get("qtyUnitCode") is None
        r["alt_qty_missing_unit"] = r.get("altQtyUnitCode") in MISSING_UNIT_CODES or r.get("altQtyUnitCode") is None
        # Raw quantities remain in raw_responses; a quantity without a valid unit
        # is unavailable even if the API's numeric placeholder equals zero.
        if r["qty_missing_unit"]:
            r["qty"] = None
        if r["alt_qty_missing_unit"]:
            r["altQty"] = None
        key_json = canonical([mode] + [r[k] for k in KEY_FIELDS])
        if key_json in seen:
            raise DataError("Clé commerciale en double dans une même réponse")
        seen.add(key_json)
        r["access_mode"] = mode
        if isinstance(partition, Selection):
            r["record_role"] = partition.role
        r["trade_key"] = digest(key_json)
        r["key_json"] = key_json
        r["record_hash"] = digest(canonical(r))
        clean.append(r)
    return clean

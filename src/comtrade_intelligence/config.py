"""Strict local configuration; no wildcard downloads or implicit aggregation."""

from __future__ import annotations

import csv
import itertools
import json
import math
import re
import tomllib
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Product:
    code: str
    label_fr: str


@dataclass(frozen=True)
class ApiConfig:
    mode: str = "auto"
    max_records: int = 500
    min_interval_seconds: float = 36.0
    max_attempts: int = 4
    timeout_seconds: float = 60.0
    daily_request_budget: int = 450
    max_partitions: int = 100


@dataclass(frozen=True)
class Partition:
    classification: str
    frequency: str
    period: str
    reporter: int
    partner: int
    flow: str
    product: str

    def params(self, mode: str, max_records: int) -> dict[str, str | int]:
        p: dict[str, str | int] = dict(
            period=self.period, reporterCode=self.reporter, partnerCode=self.partner,
            cmdCode=self.product, flowCode=self.flow,
        )
        # The current public preview documents only these five filters. Classic
        # dimensions are checked on every returned row instead of assumed.
        if mode == "authenticated":
            p.update(partner2Code=0, customsCode="C00", motCode=0,
                     maxRecords=max_records, breakdownMode="classic", includeDesc="true")
        return p

    def path(self, mode: str) -> str:
        prefix = "data/v1/get" if mode == "authenticated" else "public/v1/preview"
        return f"/{prefix}/C/{self.frequency}/{self.classification}"


@dataclass(frozen=True)
class Config:
    name: str
    database: Path
    classification: str
    frequency: str
    periods: tuple[str, ...]
    reporters: tuple[int, ...]
    partners: tuple[int, ...]
    flows: tuple[str, ...]
    products: tuple[Product, ...]
    api: ApiConfig

    def partitions(self) -> list[Partition]:
        return [Partition(self.classification, self.frequency, *x)
                for x in itertools.product(self.periods, self.reporters, self.partners,
                                           self.flows, (p.code for p in self.products))]

    def snapshot(self) -> str:
        return json.dumps(asdict(self), default=str, sort_keys=True, ensure_ascii=False)


def _keys(value: dict[str, Any], allowed: set[str], label: str) -> None:
    extra = set(value) - allowed
    if extra:
        raise ConfigError(f"{label}: champs inconnus {sorted(extra)}")


def _list(value: Any, name: str, item_type: type) -> tuple:
    if not isinstance(value, list) or not value:
        raise ConfigError(f"{name}: liste non vide obligatoire")
    if any(type(x) is not item_type for x in value) or len(value) != len(set(value)):
        raise ConfigError(f"{name}: types incorrects ou doublons")
    return tuple(value)


def load_config(path: Path) -> Config:
    try:
        with path.open("rb") as f:
            d = tomllib.load(f)
        _keys(d, {"name", "database", "products_csv", "classification", "frequency",
                  "periods", "reporters", "partners", "flows", "api"}, "configuration")
        api_data = d.get("api", {})
        _keys(api_data, set(ApiConfig.__dataclass_fields__), "api")
        api = ApiConfig(**api_data)
        if api.mode not in {"auto", "preview", "authenticated"}:
            raise ConfigError("api.mode: auto, preview ou authenticated attendu")
        for name, low, high in [("max_records", 2, 100_000), ("max_attempts", 1, 8),
                                ("daily_request_budget", 1, 500), ("max_partitions", 1, 1000)]:
            v = getattr(api, name)
            if type(v) is not int or not low <= v <= high:
                raise ConfigError(f"api.{name}: entier entre {low} et {high}")
        for name in ["min_interval_seconds", "timeout_seconds"]:
            v = getattr(api, name)
            if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
                raise ConfigError(f"api.{name}: nombre positif attendu")
        classification, frequency = d["classification"], d["frequency"]
        if classification not in {"HS", "H3", "H4", "H5", "H6"} or frequency not in {"A", "M"}:
            raise ConfigError("Nomenclature HS/H3/H4/H5/H6 et fréquence A/M requises")
        periods = _list(d["periods"], "periods", str)
        for p in periods:
            pattern = r"\d{4}" if frequency == "A" else r"\d{4}(0[1-9]|1[0-2])"
            if not re.fullmatch(pattern, p) or not 1962 <= int(p[:4]) <= 2100:
                raise ConfigError(f"Période invalide: {p}")
        reporters = _list(d["reporters"], "reporters", int)
        partners = _list(d["partners"], "partners", int)
        flows = _list(d["flows"], "flows", str)
        if any(x <= 0 for x in reporters) or any(x < 0 for x in partners):
            raise ConfigError("Reporter positif et partenaire >= 0 requis")
        if 0 in partners and len(partners) > 1:
            raise ConfigError("Ne pas mélanger Monde (0) et partenaires bilatéraux")
        if any(x not in {"M", "X"} for x in flows):
            raise ConfigError("Seuls M et X sont pris en charge pour ce pipeline classique")
        csv_path = (path.parent / d["products_csv"]).resolve()
        with csv_path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != ["code", "label_fr"]:
                raise ConfigError("CSV: en-tête exact code,label_fr requis")
            products = tuple(Product(**row) for row in reader)
        if not products or any(not isinstance(p.code, str) or not re.fullmatch(r"\d{6}", p.code)
                               or not isinstance(p.label_fr, str) or not p.label_fr.strip()
                               for p in products):
            raise ConfigError("CSV: codes HS à six chiffres et libellés non vides requis")
        if len({p.code for p in products}) != len(products):
            raise ConfigError("CSV: codes produits en double")
        cfg = Config(d["name"], (path.parent / d["database"]).resolve(), classification,
                     frequency, periods, reporters, partners, flows, products, api)
        if not isinstance(cfg.name, str) or not cfg.name.strip():
            raise ConfigError("name: nom non vide requis")
        if len(cfg.partitions()) > api.max_partitions:
            raise ConfigError("Périmètre trop grand: augmenter explicitement api.max_partitions")
        return cfg
    except (OSError, KeyError, TypeError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"Configuration/CSV illisible ou invalide ({type(e).__name__})") from e

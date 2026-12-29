"""One reusable pipeline; sector choices live only in the TOML/CSV files."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from typing import Callable

from .client import AuthenticationError, Client, REFERENCE_PATH
from .config import Config, ConfigError
from .normalize import DataError, normalize
from .store import Store

log = logging.getLogger(__name__)
REFERENCES = ("ListofReferences", "Reporters", "partnerAreas", "QuantityUnits",
              "tradeRegimes", "CustomsCodes", "ModeOfTransportCodes")


@dataclass(frozen=True)
class Result:
    run_id: str
    mode: str
    completed: int
    skipped: int
    records_received: int


def access_mode(config: Config, key: str | None, override: str | None = None) -> str:
    mode = override or config.api.mode
    if mode == "auto":
        mode = "authenticated" if key else "preview"
    if mode == "authenticated" and not key:
        raise AuthenticationError("Clé absente: utiliser configure-key ou choisir explicitement --mode preview")
    return mode


class References:
    def __init__(self, store: Store, client: Client, run_id: str, refresh: bool = False):
        self.store, self.client, self.run_id, self.refresh = store, client, run_id, refresh
        self.loaded: dict[str, dict] = {}

    def get(self, name: str) -> dict:
        if name not in REFERENCES and name not in {"HS", "H0", "H1", "H2", "H3", "H4", "H5", "H6"}:
            raise ConfigError("Référentiel non pris en charge")
        if name not in self.loaded:
            p = None if self.refresh else self.store.cached_reference(name)
            if p is None:
                log.info("Référentiel officiel: %s", name)
                r = self.client.get(REFERENCE_PATH + name + ".json")
                p = self.store.reference(name, self.run_id, r)
            self.loaded[name] = p
        return self.loaded[name]

    def validate(self, cfg: Config) -> None:
        for name in REFERENCES:
            self.get(name)
        required = {n + ".json" for n in REFERENCES[1:]} | {cfg.classification + ".json"}
        listed = {x.get("fileuri", "").rsplit("/", 1)[-1] for x in self.get("ListofReferences")["results"]}
        if not required <= listed:
            raise ConfigError("L’index officiel des référentiels a changé")
        for name, codes in [("Reporters", cfg.reporters), ("partnerAreas", cfg.partners),
                            ("tradeRegimes", cfg.flows), ("CustomsCodes", ("C00",)),
                            ("ModeOfTransportCodes", (0,))]:
            ids = {str(x["id"]) for x in self.get(name)["results"]}
            if not {str(x) for x in codes} <= ids:
                raise ConfigError(f"Codes absents du référentiel {name}")
        self.products(cfg.classification, {p.code for p in cfg.products})

    def products(self, classification: str, codes: set[str]) -> None:
        rows = {str(x["id"]): x for x in self.get(classification)["results"]}
        if not codes <= rows.keys():
            raise DataError(f"Produit absent du référentiel {classification}")
        if any(str(rows[c].get("isLeaf")) not in {"1", "True"} for c in codes):
            raise DataError(f"Produit non terminal dans {classification}; agrégation refusée")

    def units(self, rows: list[dict]) -> None:
        # This reference uses qtyCode, unlike the id field in other catalogues.
        allowed = {x["qtyCode"] for x in self.get("QuantityUnits")["results"]}
        for row in rows:
            for field in ("qtyUnitCode", "altQtyUnitCode"):
                if row.get(field) is not None and row[field] not in allowed:
                    raise DataError("Code d’unité absent du référentiel officiel QuantityUnits")


def ingest(cfg: Config, key: str | None, *, mode_override: str | None = None,
           refresh: bool = False, refresh_references: bool = False,
           store: Store | None = None, client_factory: Callable | None = None) -> Result:
    mode = access_mode(cfg, key, mode_override)
    if mode == "preview" and cfg.api.max_records > 500:
        raise ConfigError("Le mode preview est limité à 500 lignes par requête")
    owned = store is None
    store = store or Store(cfg.database)
    client = (client_factory or Client)(cfg.api, key, lambda: store.reserve_request(
        cfg.api.min_interval_seconds, cfg.api.daily_request_budget))
    run_id = store.start_run(mode, cfg.snapshot())
    completed = skipped = received = 0
    try:
        refs = References(store, client, run_id, refresh_references)
        refs.validate(cfg)
        for part in cfg.partitions():
            params = part.params(mode, cfg.api.max_records)
            pid = store.partition(mode, part.path(mode), params)
            if not refresh and store.completed(pid):
                skipped += 1
                continue
            rid = None
            try:
                with store.db:
                    store.checkpoint(pid, run_id, "running")
                log.info("Ingestion %s %s reporter=%s partenaire=%s produit=%s flux=%s (%s)",
                         part.frequency, part.period, part.reporter, part.partner, part.product, part.flow, mode)
                response = client.get(part.path(mode), params, authenticated=mode == "authenticated")
                rid = store.raw(run_id, response, "trade", pid)
                rows = normalize(response.body, part, mode, min(cfg.api.max_records, 500) if mode == "preview" else cfg.api.max_records)
                refs.units(rows)
                for classification in {r["classificationCode"] for r in rows}:
                    refs.products(classification, {r["cmdCode"] for r in rows if r["classificationCode"] == classification})
                store.apply(pid, run_id, rid, rows)
                completed += 1
                received += len(rows)
                log.info("Partition validée: %s observation(s)%s", len(rows), " (absence, pas zéro)" if not rows else "")
            except Exception as e:
                # Only exception class is persisted. Provider bodies/credential
                # values and arbitrary exception text never enter checkpoints.
                store.failed(pid, run_id, type(e).__name__, rid)
                raise
        store.finish_run(run_id, "complete")
        return Result(run_id, mode, completed, skipped, received)
    except BaseException as e:
        store.finish_run(run_id, "interrupted" if isinstance(e, (KeyboardInterrupt, SystemExit)) else "failed")
        raise
    finally:
        if owned:
            store.close()

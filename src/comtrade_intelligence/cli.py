"""French CLI, usable directly from a checkout without installing packages."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sqlite3
import sys
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from .client import ApiError
from .config import ConfigError, load_config
from .normalize import DataError
from .pipeline import access_mode, ingest
from .secrets import configure_key, get_api_key

PROJECT = Path(__file__).resolve().parents[2]


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Ingestion UN Comtrade traçable et reprise automatique")
    p.add_argument("--config", type=Path, default=PROJECT / "configs/energy.toml")
    p.add_argument("--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("plan", help="Valider le TOML/CSV et afficher le nombre de requêtes sans réseau")
    sub.add_parser("configure-key", help="Créer .env en saisie masquée (sans écraser un fichier existant)")
    run = sub.add_parser("ingest", help="Charger les partitions absentes/échouées")
    run.add_argument("--refresh", action="store_true", help="Recharger aussi les partitions terminées, conserver les révisions")
    run.add_argument("--refresh-references", action="store_true")
    run.add_argument("--mode", choices=["preview", "authenticated"])
    sub.add_parser("status", help="Inspecter la base locale sans réseau")
    export = sub.add_parser("export", help="Exporter current_trades sans réinterroger l’API")
    export.add_argument("output", type=Path)
    export.add_argument("--mode", choices=["preview", "authenticated"], required=True)
    return p


def read_db(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise ConfigError("Base absente: exécuter ingest")
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.command == "configure-key":
            configure_key(PROJECT)
            print("Clé enregistrée localement, permissions privées; .env ignoré par Git.")
            return 0
        cfg = load_config(args.config.resolve())
        key = get_api_key(PROJECT)
        if args.command == "plan":
            print(json.dumps({"name": cfg.name, "mode": access_mode(cfg, key), "database": str(cfg.database),
                              "partitions": len(cfg.partitions()), "periods": cfg.periods,
                              "reporters": cfg.reporters, "partners": cfg.partners, "flows": cfg.flows,
                              "products": [p.code for p in cfg.products],
                              "note": "Référentiels officiels vérifiés au premier chargement; aucun appel réseau ici."}, ensure_ascii=False, indent=2))
        elif args.command == "ingest":
            result = ingest(cfg, key, mode_override=args.mode, refresh=args.refresh,
                            refresh_references=args.refresh_references)
            print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
        elif args.command == "status":
            with closing(read_db(cfg.database)) as db:
                print(json.dumps({"database": str(cfg.database),
                                  "observations": [dict(r) for r in db.execute("SELECT access_mode,count(*) AS count FROM current_trades GROUP BY access_mode")],
                                  "checkpoints": [dict(r) for r in db.execute("SELECT p.mode,c.status,count(*) AS count FROM checkpoints c JOIN partitions p ON p.id=c.partition_id GROUP BY p.mode,c.status")],
                                  "versions": db.execute("SELECT count(*) FROM trade_versions").fetchone()[0],
                                  "raw_responses": db.execute("SELECT count(*) FROM raw_responses").fetchone()[0],
                                  "last_runs": [dict(r) for r in db.execute("SELECT id,mode,status,started_at,finished_at FROM runs ORDER BY started_at DESC LIMIT 5")]}, ensure_ascii=False, indent=2))
        elif args.command == "export":
            if args.output.exists():
                raise ConfigError("Export existant: choisir un autre chemin pour le préserver")
            with closing(read_db(cfg.database)) as db:
                cur = db.execute("SELECT * FROM current_trades WHERE access_mode=? ORDER BY period,reporter_code,product_code,flow", (args.mode,))
                with args.output.open("x", encoding="utf-8", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow([c[0] for c in cur.description])
                    writer.writerows(cur)
            print(f"Export local créé: {args.output}")
        return 0
    except (ApiError, ConfigError, DataError, ValueError) as e:
        logging.error("%s", e)
        return 2
    except sqlite3.Error:
        logging.error("Erreur SQLite: transaction annulée. Vérifier les accès et l’absence de sélecteurs recouvrants.")
        return 2
    except OSError:
        logging.error("Erreur d’accès aux fichiers locaux; vérifier chemins et permissions.")
        return 2
    except KeyboardInterrupt:
        logging.warning("Interrompu: les partitions déjà validées seront reprises automatiquement.")
        return 130


if __name__ == "__main__":
    sys.exit(main())

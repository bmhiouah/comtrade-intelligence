"""French CLI, usable directly from a checkout without installing packages."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sqlite3
import sys
import tomllib
from contextlib import closing
from dataclasses import asdict
from pathlib import Path

from .client import ApiError
from .config import ConfigError, load_config
from .normalize import DataError
from .pipeline import access_mode, ingest
from .pipeline import simple_scope_key
from .coverage import scope_for_key, report_scope, read_snapshot
from .store import find_partition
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
    sub.add_parser("energy-plan", help="Planifier HS27 mondial annuel 2024/2025 à partir des disponibilités officielles")
    sub.add_parser("italy-collect", help="Refresh Italian gas entry flows and schedules")
    collect = sub.add_parser("energy-collect", help="Collecter/reprendre le périmètre mondial planifié")
    collect.add_argument("--refresh", action="store_true")
    sub.add_parser("coverage", help="Rapport de couverture du périmètre sélectionné")
    sub.add_parser("integrity", help="Vérifier les empreintes brutes et l’intégrité SQLite")
    server = sub.add_parser("serve", help="Ouvrir le serveur local de la plateforme visuelle")
    server.add_argument("--port", type=int, default=8765)
    sub.add_parser("launch", help="Lancer l’explorateur local et ouvrir son interface")
    export = sub.add_parser("export", help="Exporter current_trades sans réinterroger l’API")
    export.add_argument("output", type=Path)
    export.add_argument("--mode", choices=["preview", "authenticated"], required=True)
    export.add_argument("--allow-partial", action="store_true", help="Exporter explicitement des snapshots partiels avec leur état")
    export.add_argument("--role", choices=["detail", "control"], default="detail")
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
        if args.command == "italy-collect":
            from .italy import collect
            collect(PROJECT / "data/italy.sqlite3")
            return 0
        if args.command == "configure-key":
            configure_key(PROJECT)
            print("Clé enregistrée localement, permissions privées; .env ignoré par Git.")
            return 0
        if args.command == "launch":
            from .launch import launch
            print(launch())
            return 0
        config_path = args.config.resolve()
        if args.command.startswith("energy-") and config_path == (PROJECT / "configs/energy.toml"):
            config_path = PROJECT / "configs/energy_world_2024_2025.toml"
        with config_path.open("rb") as f:
            is_energy = tomllib.load(f).get("scope_kind") == "energy_global"
        if is_energy:
            from .energy_plan import load_energy_config, energy_scope_key
            cfg = load_energy_config(config_path)
        else:
            cfg = load_config(config_path)
        key = None if args.command == "serve" else get_api_key(PROJECT)
        if args.command in {"energy-plan", "energy-collect"}:
            from .collector import energy_collect
            report = energy_collect(cfg, key, plan_only=args.command == "energy-plan",
                                    refresh=getattr(args, "refresh", False))
            output = cfg.database.parent / "energy_coverage.json"
            output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            summary = {k: v for k, v in report.items() if k not in {"plan", "partitions", "dataset_coverage"}}
            summary["estimate"] = report.get("plan", {}).get("estimate", report.get("plan", {}).get("estimates"))
            summary["report"] = str(output)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0 if args.command == "energy-plan" or report["all_verified"] else 3
        elif args.command == "serve":
            from .server import serve
            serve(cfg.database, args.port)
            return 0
        elif args.command == "plan" and not is_energy:
            print(json.dumps({"name": cfg.name, "mode": access_mode(cfg, key), "database": str(cfg.database),
                              "partitions": len(cfg.partitions()), "periods": cfg.periods,
                              "reporters": cfg.reporters, "partners": cfg.partners, "flows": cfg.flows,
                              "products": [p.code for p in cfg.products],
                              "note": "Référentiels officiels vérifiés au premier chargement; aucun appel réseau ici."}, ensure_ascii=False, indent=2))
        elif args.command == "ingest" and not is_energy:
            result = ingest(cfg, key, mode_override=args.mode, refresh=args.refresh,
                            refresh_references=args.refresh_references)
            print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
        elif args.command in {"status", "coverage", "integrity"}:
            with closing(read_db(cfg.database)) as db:
                if args.command == "integrity":
                    from .collector import integrity_report
                    print(json.dumps(integrity_report(db), ensure_ascii=False, indent=2))
                    return 0
                scope_key = energy_scope_key(cfg) if is_energy else simple_scope_key(cfg, access_mode(cfg, key))
                sid = scope_for_key(db, scope_key)
                report = report_scope(db, sid) if sid else {"all_verified": False, "state": "not_planned"}
                if args.command == "coverage":
                    print(json.dumps({k: v for k, v in report.items() if k not in {"plan", "partitions", "dataset_coverage"}}, ensure_ascii=False, indent=2))
                    return 0 if report["all_verified"] else 3
                print(json.dumps({"database": str(cfg.database),
                                  "database_totals": [dict(r) for r in db.execute("SELECT access_mode,count(*) AS count FROM current_trades GROUP BY access_mode")],
                                  "selected_scope": {k: v for k, v in report.items() if k not in {"plan", "partitions", "dataset_coverage"}},
                                  "checkpoints": [dict(r) for r in db.execute("SELECT p.mode,c.status,count(*) AS count FROM checkpoints c JOIN partitions p ON p.id=c.partition_id GROUP BY p.mode,c.status")],
                                  "versions": db.execute("SELECT count(*) FROM trade_versions").fetchone()[0],
                                  "raw_responses": db.execute("SELECT count(*) FROM raw_responses").fetchone()[0],
                                  "last_runs": [dict(r) for r in db.execute("SELECT id,mode,status,started_at,finished_at FROM runs ORDER BY started_at DESC LIMIT 5")]}, ensure_ascii=False, indent=2))
        elif args.command == "export":
            if args.output.exists():
                raise ConfigError("Export existant: choisir un autre chemin pour le préserver")
            with closing(read_db(cfg.database)) as db:
                with read_snapshot(db):
                    scope_key = energy_scope_key(cfg) if is_energy else simple_scope_key(cfg, args.mode)
                    sid = scope_for_key(db, scope_key)
                    report = report_scope(db, sid) if sid else None
                    if not args.allow_partial and (report is None or not report["all_verified"]):
                        raise ConfigError("Couverture non vérifiée : reprendre la collecte ou utiliser explicitement --allow-partial")
                    if report:
                        states = {p["partition_id"]: p["state"] for p in report["partitions"] if p["role"] == args.role}
                    elif not is_energy and args.allow_partial:
                        states = {pid: "legacy_unverified" for p in cfg.partitions()
                                  if (pid := find_partition(db, args.mode, p.path(args.mode), p.params(args.mode, cfg.api.max_records)))}
                    else:
                        raise ConfigError("Périmètre non planifié")
                    if not states:
                        raise ConfigError("Aucune partition dans ce périmètre")
                    marks = ",".join("?" for _ in states)
                    cur = db.execute(f"SELECT * FROM current_trades WHERE access_mode=? AND partition_id IN ({marks}) ORDER BY period,reporter_code,product_code,flow", (args.mode, *states))
                    columns = [c[0] for c in cur.description]
                    with args.output.open("x", encoding="utf-8", newline="") as f:
                        writer = csv.writer(f)
                        writer.writerow(columns + ["coverage_state"])
                        for row in cur:
                            writer.writerow(tuple(row) + (states[row["partition_id"]],))
            print(f"Export local créé: {args.output}")
        else:
            raise ConfigError("Utiliser energy-plan/energy-collect pour ce périmètre mondial")
        return 0
    except (ApiError, ConfigError, DataError, ValueError, RuntimeError) as e:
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

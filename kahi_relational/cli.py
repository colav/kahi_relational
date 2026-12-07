"""Línea de comandos: kahi-relational {ddl,load,validate,publish,rollback}.

La contraseña de ClickHouse se lee de la variable de entorno CH_PASSWORD (nunca como argumento,
para que no quede en la lista de procesos).
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from .ddl import all_ddl
from .schema import COLLECTIONS, TABLES

DEFAULT_RUNS = "/storage/fvergara_data/kahi_relational/runs"


def _ch_args(p):
    p.add_argument("--ch-host", default="127.0.0.1")
    p.add_argument("--ch-port", type=int, default=18123)
    p.add_argument("--ch-user", default="kahi_etl")
    p.add_argument("--database", default="kahi")


def _client(p, a):
    password = os.environ.get("CH_PASSWORD")
    if password is None:
        p.error("falta la variable de entorno CH_PASSWORD")
    from .loader import connect
    return connect(a.ch_host, a.ch_port, a.ch_user, password)


def _validate(client, a, stats_path):
    from .validate import Validator, format_report
    from .loader import staging_db
    stats = json.loads(Path(stats_path).read_text())
    if stats.get("database") != staging_db(a.database):
        raise SystemExit(f"la carga está en {stats.get('database')!r}, no en "
                         f"{staging_db(a.database)!r} (--database {a.database})")
    report = Validator(client, a.database, stats, stats.get("suffix", "_tmp")).run()
    report["stats"] = str(stats_path)
    report["validated_at"] = datetime.now().isoformat(timespec="seconds")
    out = Path(stats_path).with_name("validation.json")
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    logging.info("validación:\n%s\nreporte: %s", format_report(report), out)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(prog="kahi-relational")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("ddl", help="imprime el DDL de las 75 tablas")
    d.add_argument("--database", default="kahi")
    d.add_argument("--suffix", default="")

    ld = sub.add_parser("load", help="carga Mongo → ClickHouse en <database>_staging.<tabla><suffix>")
    _ch_args(ld)
    ld.add_argument("--mongo-uri", default="mongodb://localhost:27017")
    ld.add_argument("--mongo-db", required=True)
    ld.add_argument("--suffix", default="_tmp")
    ld.add_argument("--collections", default=",".join(COLLECTIONS),
                    help="lista separada por comas")
    g = ld.add_mutually_exclusive_group()
    g.add_argument("--limit", type=int, help="primeros N documentos por colección")
    g.add_argument("--sample", type=int, help="N documentos al azar por colección ($sample)")
    ld.add_argument("--batch-docs", type=int, default=1000)
    ld.add_argument("--batch-rows", type=int, default=100_000)
    ld.add_argument("--stats-dir", default=DEFAULT_RUNS)
    ld.add_argument("--validate", action="store_true", help="valida al terminar la carga")

    for name, text in (("validate", "validaciones 1–9 de una carga (escribe validation.json)"),
                       ("publish", "valida y, si pasa, publica <tabla>_tmp como <database>.<tabla>")):
        sp = sub.add_parser(name, help=text)
        _ch_args(sp)
        sp.add_argument("--stats", required=True, help="stats.json de la carga")

    rb = sub.add_parser("rollback", help="intercambia <tabla> y <tabla>_prev")
    _ch_args(rb)

    a = p.parse_args(argv)
    if a.cmd == "ddl":
        sys.stdout.write(all_ddl(a.database, a.suffix))
        return 0

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    client = _client(p, a)

    if a.cmd == "load":
        collections = [c.strip() for c in a.collections.split(",") if c.strip()]
        unknown = set(collections) - set(COLLECTIONS)
        if unknown:
            p.error(f"colecciones desconocidas: {sorted(unknown)}")
        from .etl import run
        from .loader import staging_db
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        stats_path = os.path.join(a.stats_dir, f"{a.mongo_db}_{stamp}", "stats.json")
        stats = run(a.mongo_uri, a.mongo_db, client, staging_db(a.database), collections, a.suffix, a.limit,
                    a.sample, a.batch_docs, a.batch_rows, stats_path)
        errors = sum(c["errors"] for c in stats["collections"].values())
        logging.info("stats: %s | errores=%d", stats_path, errors)
        if a.validate:
            return 0 if _validate(client, a, stats_path)["status"] == "ok" else 1
        return 1 if errors else 0

    if a.cmd == "validate":
        return 0 if _validate(client, a, a.stats)["status"] == "ok" else 1

    from .load_info import record_publish, record_rollback
    from .publish import publish, rollback
    if a.cmd == "publish":
        report = _validate(client, a, a.stats)
        if not report["publishable"]:
            logging.error("no se publica: %s", "carga parcial" if report["partial_run"]
                          else "hay validaciones que fallan")
            return 1
        publish(client, a.database, TABLES, report["suffix"])
        row = record_publish(client, a.database, json.loads(Path(a.stats).read_text()), report,
                             a.stats)
        logging.info("load_info: %s, datos de Kahi al %s", row["load_id"], row["data_cutoff"])
        return 0

    if a.cmd == "rollback":
        if rollback(client, a.database, TABLES):
            row = record_rollback(client, a.database)
            logging.info("load_info: vigente %s", row and row["load_id"])
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())

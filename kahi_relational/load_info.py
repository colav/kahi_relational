"""Tabla <db>.load_info: qué carga está publicada y a qué fecha de Kahi corresponde.

Una fila por publicación o reversión; la vigente es la más reciente:

    SELECT * FROM kahi.load_info ORDER BY recorded_at DESC LIMIT 1

No forma parte de las 75 tablas ni del intercambio de publish/rollback: vive solo en <db>.
"""

from datetime import datetime, timezone
from pathlib import Path

from . import __version__

TABLE = "load_info"

COLUMNS = [
    ("recorded_at", "DateTime64(6, 'UTC')", "momento del registro (publicación o reversión)"),
    ("event", "LowCardinality(String)", "publish o rollback"),
    ("load_id", "String", "carpeta de la carga (la de stats.json)"),
    ("mongo_db", "String", "base de Kahi en MongoDB que se cargó"),
    ("data_cutoff", "Nullable(DateTime('UTC'))",
     "última ejecución de un plugin registrada en <mongo_db>.log: los datos son Kahi a esa fecha"),
    ("load_started_at", "DateTime('UTC')", "inicio de la carga"),
    ("load_finished_at", "DateTime('UTC')", "fin de la carga"),
    ("published_at", "DateTime('UTC')", "publicación de esta carga"),
    ("docs", "Map(String, UInt64)", "documentos leídos por colección de Mongo"),
    ("rows", "Map(String, UInt64)", "filas cargadas por tabla"),
    ("validation_status", "LowCardinality(String)", "resultado de las validaciones"),
    ("validation_warnings", "Array(String)", "validaciones en aviso: número, nombre y detalle"),
    ("code_version", "String", "versión de kahi_relational que hizo la carga"),
]


def create_sql(database):
    cols = ",\n  ".join(f"`{n}` {t} COMMENT '{c}'" for n, t, c in COLUMNS)
    return (f"CREATE TABLE IF NOT EXISTS `{database}`.`{TABLE}` (\n  {cols}\n) "
            f"ENGINE = MergeTree ORDER BY recorded_at "
            f"COMMENT 'Cargas publicadas; la vigente es la de recorded_at más reciente'")


def data_cutoff(mongo_db):
    """Última ejecución correcta (status 0) en la colección log de Kahi, o None."""
    r = list(mongo_db["log"].aggregate([{"$match": {"status": 0}},
                                        {"$group": {"_id": None, "t": {"$max": "$time"}}}]))
    t = r[0]["t"] if r else None
    return datetime.fromtimestamp(t, timezone.utc).isoformat() if t else None


def _dt(value):
    if value is None or isinstance(value, datetime):
        return value
    d = datetime.fromisoformat(value)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def build_row(stats, report, load_id, published_at, event="publish", recorded_at=None):
    warnings = [f"{c['number']}. {c['name']}: {c['detail']}"
                for c in report["checks"] if c["status"] == "aviso"]
    return {
        "recorded_at": _dt(recorded_at) or datetime.now(timezone.utc),
        "event": event,
        "load_id": load_id,
        "mongo_db": stats["mongo_db"],
        "data_cutoff": _dt(stats.get("data_cutoff")),
        "load_started_at": _dt(stats["started_at"]),
        "load_finished_at": _dt(stats["finished_at"]),
        "published_at": _dt(published_at),
        "docs": {c: s["docs"] for c, s in stats["collections"].items()},
        "rows": stats["rows"],
        "validation_status": report["status"],
        "validation_warnings": warnings,
        "code_version": stats.get("code_version", __version__),
    }


def _insert(client, database, row):
    client.command(create_sql(database))
    names = [n for n, _, _ in COLUMNS]
    client.insert(TABLE, [[row[n] for n in names]], column_names=names, database=database)


def record_publish(client, database, stats, report, stats_path, published_at=None):
    row = build_row(stats, report, Path(stats_path).parent.name,
                    published_at or datetime.now(timezone.utc))
    _insert(client, database, row)
    return row


def record_rollback(client, database):
    """Tras un rollback vuelve a estar vigente la carga anterior: la última con otro load_id."""
    client.command(create_sql(database))
    names = [n for n, _, _ in COLUMNS]
    rows = client.query(f"SELECT {', '.join(names)} FROM `{database}`.`{TABLE}` "
                        f"ORDER BY recorded_at DESC").named_results()
    rows = list(rows)
    if not rows:
        return None
    target = next((r for r in rows if r["load_id"] != rows[0]["load_id"]), None)
    if target is None:
        return None
    row = dict(target, event="rollback", recorded_at=datetime.now(timezone.utc))
    _insert(client, database, row)
    return row

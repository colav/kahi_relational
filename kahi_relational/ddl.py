"""DDL de ClickHouse generado desde schema.py."""

from .schema import TABLES


def _q(name):
    return f"`{name}`"


def _nullable_key(table):
    types = dict(table.columns)
    keys = set(table.order_by) | {c for _, cols in table.projections for c in cols}
    return any("Nullable" in types[k] for k in keys)


def create_table_sql(table, database, suffix=""):
    lines = [f"    {_q(c)} {t}" for c, t in table.columns]
    lines += [f"    PROJECTION {name} (SELECT * ORDER BY ({', '.join(map(_q, cols))}))"
              for name, cols in table.projections]
    settings = "\nSETTINGS allow_nullable_key = 1" if _nullable_key(table) else ""
    return (f"CREATE TABLE {_q(database)}.{_q(table.name + suffix)}\n(\n" + ",\n".join(lines)
            + f"\n)\nENGINE = MergeTree\nORDER BY ({', '.join(map(_q, table.order_by))})"
            + settings)


def all_ddl(database, suffix="", tables=TABLES):
    return ";\n\n".join(create_table_sql(t, database, suffix) for t in tables) + ";\n"

"""Carga por lotes en ClickHouse (clickhouse-connect)."""

from collections import Counter, defaultdict

import clickhouse_connect

from .ddl import create_table_sql
from .schema import BY_NAME


def staging_db(database):
    """Base donde se cargan <tabla>_tmp y queda <tabla>_prev; los lectores solo ven `database`."""
    return f"{database}_staging"


def connect(host, port, user, password, secure=False):
    return clickhouse_connect.get_client(host=host, port=port, username=user, password=password,
                                         secure=secure, compress=True,
                                         settings={"max_insert_threads": 4})


class Loader:
    """Acumula filas por tabla y las inserta en bloques de batch_rows en <tabla><suffix>."""

    def __init__(self, client, database, suffix="_tmp", batch_rows=100_000):
        self.client, self.database, self.suffix = client, database, suffix
        self.batch_rows = batch_rows
        self.buffers = defaultdict(list)
        self.inserted = Counter()

    def target(self, table):
        return f"{table}{self.suffix}"

    def create_tables(self, tables):
        """Crea la base si falta y recrea vacías las tablas de destino (con el sufijo)."""
        self.client.command(f"CREATE DATABASE IF NOT EXISTS `{self.database}`")
        for t in tables:
            self.client.command(f"DROP TABLE IF EXISTS `{self.database}`.`{self.target(t.name)}`")
            self.client.command(create_table_sql(t, self.database, self.suffix))

    def add(self, rows_by_table):
        for table, rows in rows_by_table.items():
            if not rows:
                continue
            cols = BY_NAME[table].column_names
            buf = self.buffers[table]
            buf.extend([[r.get(c) for c in cols] for r in rows])
            if len(buf) >= self.batch_rows:
                self._insert(table)

    def flush(self):
        for table in list(self.buffers):
            self._insert(table)

    def _insert(self, table):
        buf = self.buffers.pop(table, None)
        if not buf:
            return
        self.client.insert(self.target(table), buf, column_names=BY_NAME[table].column_names,
                           database=self.database)
        self.inserted[table] += len(buf)

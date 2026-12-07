"""Tabla load_info: fila de una publicación y fecha de corte de Kahi."""

from datetime import datetime, timezone

from kahi_relational.load_info import COLUMNS, build_row, create_sql, data_cutoff

STATS = {"mongo_db": "kahi", "data_cutoff": "2026-11-20T17:02:43+00:00",
         "started_at": "2026-12-07T06:09:11.075362+00:00",
         "finished_at": "2026-12-07T06:58:02+00:00",
         "collections": {"works": {"docs": 3184119}, "person": {"docs": 1713144}},
         "rows": {"works": 3184119, "work_authors": 17268667}}
REPORT = {"status": "ok", "checks": [
    {"number": 6, "name": "lista blanca", "status": "ok", "detail": "ninguna"},
    {"number": 7, "name": "_id con forma de DOI de relleno (informe)", "status": "aviso",
     "detail": "15 obras, ej. ['10.0000/00']"}]}


class FakeLog:
    def __init__(self, docs):
        self.docs = docs

    def aggregate(self, pipeline):
        times = [d["time"] for d in self.docs if d["status"] == 0]
        return [{"_id": None, "t": max(times)}] if times else []


def test_build_row():
    row = build_row(STATS, REPORT, "kahi_20261207_060910", "2026-12-07T18:21:06+00:00")
    assert set(row) == {n for n, _, _ in COLUMNS}
    assert row["data_cutoff"] == datetime(2026, 11, 20, 17, 2, 43, tzinfo=timezone.utc)
    assert row["docs"] == {"works": 3184119, "person": 1713144}
    assert row["validation_warnings"] == [
        "7. _id con forma de DOI de relleno (informe): 15 obras, ej. ['10.0000/00']"]
    assert row["event"] == "publish" and row["load_id"] == "kahi_20261207_060910"


def test_data_cutoff_uses_last_successful_run():
    db = {"log": FakeLog([{"time": 1795194163, "status": 0}, {"time": 1795200000, "status": 1}])}
    assert data_cutoff(db) == "2026-11-20T17:02:43+00:00"
    assert data_cutoff({"log": FakeLog([])}) is None


def test_create_sql_has_comments():
    sql = create_sql("kahi")
    assert sql.startswith("CREATE TABLE IF NOT EXISTS `kahi`.`load_info`")
    assert sql.count("COMMENT") == len(COLUMNS) + 1

"""Validaciones 1–8, publicación y reversión contra el ClickHouse de desarrollo (CH_TEST=1)."""

import copy
import os
import uuid

import pytest

from kahi_relational.load_info import record_publish, record_rollback
from kahi_relational.loader import Loader, connect, staging_db
from kahi_relational.publish import publish, rollback
from kahi_relational.schema import TABLES
from kahi_relational.transform import MODULES, Emitter
from kahi_relational.validate import Validator

pytestmark = pytest.mark.skipif(os.environ.get("CH_TEST") != "1", reason="requiere CH_TEST=1")


@pytest.fixture(scope="module")
def client():
    return connect(os.environ.get("CH_HOST", "127.0.0.1"), int(os.environ.get("CH_PORT", 18123)),
                   os.environ.get("CH_USER", "kahi_etl"), os.environ["CH_PASSWORD"])


@pytest.fixture
def database(client):
    name = f"kahi_test_{uuid.uuid4().hex[:8]}"
    yield name
    for db in (name, staging_db(name)):
        client.command(f"DROP DATABASE IF EXISTS `{db}`")


def load(client, database, docs, skip=()):
    """Carga los fixtures en <database>_staging.<tabla>_tmp y devuelve un stats como el del ETL."""
    loader = Loader(client, staging_db(database), "_tmp", batch_rows=10)
    loader.create_tables(TABLES)
    em = Emitter(strict=True)
    stats = {"database": staging_db(database), "suffix": "_tmp", "sample": None, "limit": None, "collections": {}}
    for collection, items in docs.items():
        items = [d for d in items if str(d["_id"]) not in skip]
        for d in items:
            MODULES[collection].transform(d, em)
        loader.add(em.take_rows())
        stats["collections"][collection] = {"docs": len(items), "mongo_count": len(items),
                                            "errors": 0, "error_samples": []}
    loader.add({"topics": list(em.topics.values())})
    loader.flush()
    stats["rows"] = dict(loader.inserted)
    stats["dropped"] = {}
    return stats


def checks(report):
    return {c["number"]: c for c in report["checks"]}


def test_clean_load_is_publishable_with_reports(client, database, docs):
    stats = load(client, database, docs)
    report = Validator(client, database, stats).run()
    c = checks(report)
    assert [c[i]["status"] for i in (1, 2, 3, 4, 6)] == ["ok"] * 5
    assert c[5]["status"] == "aviso"  # los fixtures no traen las personas/afiliaciones citadas
    assert c[7]["status"] == "aviso"
    assert sorted(c[7]["data"]["ejemplos"]) == ["10.0000/00", "10.0001/756"]
    assert c[8]["status"] == "omitida"  # aún no hay versión publicada
    assert c[9]["status"] == "ok"
    assert report["status"] == "ok" and report["publishable"]


def test_duplicate_id_fails(client, database, docs):
    stats = load(client, database, docs)
    client.command(f"INSERT INTO `{staging_db(database)}`.works_tmp (work_id, author_count) "
                   f"VALUES ('W1949639690', 0)")
    stats["rows"]["works"] += 1
    report = Validator(client, database, stats).run()
    assert checks(report)[3]["status"] == "falla"
    assert checks(report)[3]["data"]["works"] == {"duplicados": 1, "ejemplos": ["W1949639690"]}
    assert not report["publishable"]


def test_national_id_in_table_fails(client, database, docs):
    stats = load(client, database, docs)
    client.command(f"INSERT INTO `{staging_db(database)}`.person_external_ids_tmp (person_id, source, id) "
                   f"VALUES ('0001497861', 'Cédula de Ciudadanía', 'SINTETICO')")
    stats["rows"]["person_external_ids"] += 1
    report = Validator(client, database, stats).run()
    assert checks(report)[6]["status"] == "falla"
    assert report["status"] == "falla"


def test_identity_document_in_external_ids_fails(client, database, docs):
    stats = load(client, database, docs)
    client.command(f"INSERT INTO `{staging_db(database)}`.work_external_ids_tmp (work_id, source, id) "
                   f"VALUES ('W1949639690', 'ciarp', '7-12345678-1794712052')")
    stats["rows"]["work_external_ids"] += 1
    report = Validator(client, database, stats).run()
    c9 = checks(report)[9]
    assert c9["status"] == "falla" and not report["publishable"]
    assert c9["data"] == {"work_external_ids": {"filas": 1, "fuentes": ["ciarp"]}}
    assert "12345678" not in str(report)  # el reporte no repite el documento


def test_row_count_mismatch_fails(client, database, docs):
    stats = load(client, database, docs)
    stats["rows"]["work_authors"] += 1  # el ETL dice que emitió una fila que no está
    report = Validator(client, database, stats).run()
    assert checks(report)[2]["data"]["work_authors"]["etl"] == \
        checks(report)[2]["data"]["work_authors"]["clickhouse"] + 1
    assert checks(report)[2]["status"] == "falla"


def test_partial_run_is_not_publishable(client, database, docs):
    stats = load(client, database, docs)
    stats["sample"] = 20000
    report = Validator(client, database, stats).run()
    assert report["status"] == "ok" and report["partial_run"] and not report["publishable"]


def test_publish_reload_and_rollback(client, database, docs):
    staging = staging_db(database)
    count = lambda t, db=database: client.command(f"SELECT count() FROM `{db}`.`{t}`")  # noqa: E731
    load(client, database, docs)
    publish(client, database, TABLES)
    assert count("works") == 4
    assert not client.command(f"EXISTS TABLE `{staging}`.works_tmp")
    # los lectores solo tienen permiso sobre <database>: allí no hay tablas _tmp ni _prev
    assert not client.command(f"SELECT count() FROM system.tables WHERE database = '{database}' "
                              f"AND (endsWith(name, '_tmp') OR endsWith(name, '_prev'))")

    # nueva versión sin la obra 10.0001/756: la validación 8 informa que desaparece
    stats = load(client, database, copy.deepcopy(docs), skip={"10.0001/756"})
    c8 = checks(Validator(client, database, stats).run())[8]
    assert c8["status"] == "aviso"
    assert c8["data"]["works"]["desaparecen"] == 1
    assert c8["data"]["works"]["ejemplos"] == ["10.0001/756"]

    publish(client, database, TABLES)
    assert (count("works"), count("works_prev", staging)) == (3, 4)
    rollback(client, database, TABLES)
    assert (count("works"), count("works_prev", staging)) == (4, 3)


def test_load_info_follows_publish_and_rollback(client, database, docs):
    current = lambda: client.command(  # noqa: E731
        f"SELECT load_id FROM `{database}`.load_info ORDER BY recorded_at DESC LIMIT 1")
    for load_id in ("carga_a", "carga_b"):
        stats = load(client, database, copy.deepcopy(docs))
        stats.update(mongo_db="kahi_test", started_at="2026-12-07T06:00:00+00:00",
                     finished_at="2026-12-07T07:00:00+00:00", data_cutoff=None)
        report = Validator(client, database, stats).run()
        publish(client, database, TABLES)
        record_publish(client, database, stats, report, f"/runs/{load_id}/stats.json")
    assert current() == "carga_b"
    assert record_rollback(client, database)["load_id"] == "carga_a"
    assert current() == "carga_a"
    record_rollback(client, database)  # repetirlo lo deshace, como rollback
    assert current() == "carga_b"
    assert client.command(f"SELECT count() FROM `{database}`.load_info") == 4

"""Carga de los fixtures en el ClickHouse de desarrollo. Solo corre con CH_TEST=1.

Variables: CH_HOST (127.0.0.1), CH_PORT (18123), CH_USER (kahi_etl), CH_PASSWORD.
Crea una base temporal kahi_test_<pid> y la borra al terminar.
"""

import os
from datetime import date

import pytest

from kahi_relational.loader import Loader, connect
from kahi_relational.schema import TABLES
from kahi_relational.transform import MODULES, Emitter

pytestmark = pytest.mark.skipif(os.environ.get("CH_TEST") != "1", reason="requiere CH_TEST=1")


@pytest.fixture(scope="module")
def loaded(docs):
    client = connect(os.environ.get("CH_HOST", "127.0.0.1"), int(os.environ.get("CH_PORT", 18123)),
                     os.environ.get("CH_USER", "kahi_etl"), os.environ["CH_PASSWORD"])
    database = f"kahi_test_{os.getpid()}"
    loader = Loader(client, database, suffix="_tmp", batch_rows=10)
    loader.create_tables(TABLES)
    em = Emitter(strict=True)
    for collection, items in docs.items():
        for d in items:
            MODULES[collection].transform(d, em)
            loader.add(em.take_rows())
    loader.add({"topics": list(em.topics.values())})
    loader.flush()
    yield client, database, loader
    client.command(f"DROP DATABASE IF EXISTS `{database}`")


def test_counts_match_inserted(loaded, docs):
    client, database, loader = loaded
    for table, n in loader.inserted.items():
        got = client.command(f"SELECT count() FROM `{database}`.`{table}_tmp`")
        assert got == n, table
    assert loader.inserted["works"] == len(docs["works"])


def test_values_round_trip(loaded):
    client, database, _ = loaded
    r = client.query(f"SELECT doi, year_published, oa_status, primary_topic_id FROM "
                     f"`{database}`.works_tmp WHERE work_id = 'W1949639690'").result_rows
    assert r == [(None, 2005, "green", "T10479")]
    r = client.query(f"SELECT start_date, end_date FROM `{database}`.person_affiliations_tmp "
                     f"WHERE person_id = '0001497861' AND affiliation_id = '00jb9vg53'").result_rows
    assert r == [(date(2018, 1, 2), None)]
    r = client.query(f"SELECT id_parts['COD_RH'] FROM `{database}`.work_external_ids_tmp "
                     f"WHERE work_id = '10.0000/00' AND source = 'scienti'").result_rows
    assert r == [("0000038740",)]


def test_word_search_in_inverted_index(loaded):
    client, database, _ = loaded
    r = client.query(f"SELECT work_id FROM `{database}`.work_abstracts_tmp WHERE "
                     f"has(JSONExtractKeys(abstract_inverted_index), 'ferrocemento,')").result_rows
    assert r == [("W1949639690",)]

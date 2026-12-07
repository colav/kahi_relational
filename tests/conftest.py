import copy
from pathlib import Path

import pytest
from bson import json_util

from kahi_relational.transform import MODULES, Emitter

FIXTURES = Path(__file__).parent / "fixtures" / "colav_kahi.json"


@pytest.fixture(scope="session")
def docs():
    """Documentos reales de la base kahi de colav.co (personas anonimizadas), por colección."""
    return json_util.loads(FIXTURES.read_text())


@pytest.fixture
def doc(docs):
    def get(collection, _id):
        for d in docs[collection]:
            if str(d["_id"]) == _id:
                return copy.deepcopy(d)
        raise KeyError(f"{collection} {_id} no está en los fixtures")
    return get


def transform(collection, document):
    em = Emitter(strict=True)
    MODULES[collection].transform(document, em)
    return em


@pytest.fixture
def run():
    return transform

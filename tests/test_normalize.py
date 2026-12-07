from datetime import date

from bson import Int64, ObjectId

from kahi_relational.normalize import (ext_id, id_str, inverted_index_json, norm_doi,
                                       norm_openalex, preferred_name, provenance, to_date, to_int,
                                       to_str, to_uint)


def test_dates_unix_seconds_in_utc():
    assert to_date(-1) is None  # desconocida
    assert to_date(None) is None
    # persona 0001497861, afiliación 00jb9vg53: medianoche UTC
    assert to_date(1514851200) == date(2018, 1, 2)
    # convocatoria Minciencias: medianoche de Colombia (05:00 UTC), mismo día
    assert to_date(1614229200) == date(2021, 2, 25)
    assert to_date(Int64(1514851200)) == date(2018, 1, 2)
    assert to_date("1514851200") == date(2018, 1, 2)
    assert to_date("sin fecha") is None
    assert to_date(-2208988801) is None  # antes de 1900: fuera de Date32


def test_numbers():
    assert to_int("13") == 13
    assert to_int(True) is None
    assert to_uint(-5) is None
    assert to_int(float("nan")) is None


def test_strings_and_ids():
    assert to_str("") is None
    assert to_str("  ") is None
    assert to_str(1692) == "1692"
    assert id_str(ObjectId("6aed38de76ca5d23837a52f7")) == "6aed38de76ca5d23837a52f7"


def test_doi_and_openalex():
    assert norm_doi("https://doi.org/10.1037/XGE0000585") == "10.1037/xge0000585"
    assert norm_doi("doi: 10.3823/1272") == "10.3823/1272"
    assert norm_openalex("https://openalex.org/W1492375252") == "W1492375252"
    assert norm_openalex("https://openalex.org/T10479") == "T10479"
    assert norm_openalex("https://openalex.org/subfields/1800") == "1800"
    assert norm_openalex("COL0013951") == "COL0013951"


def test_external_id_object():
    # obra 10.0000/00, fuente scienti
    value, parts = ext_id({"COD_RH": "0000038740", "COD_PRODUCTO": "20"})
    assert value == "COD_PRODUCTO=20;COD_RH=0000038740"
    assert parts == {"COD_PRODUCTO": "20", "COD_RH": "0000038740"}
    assert ext_id("1949639690") == ("1949639690", {})


def test_preferred_name():
    names = [{"name": "Universidad de Antioquia", "lang": "es"},
             {"name": "University of Antioquia", "lang": "en"}]
    assert preferred_name(names[::-1]) == "Universidad de Antioquia"
    assert preferred_name([{"name": "Uni", "lang": "pt"}, {"name": "Univ", "lang": "en"}]) == "Univ"
    assert preferred_name([{"name": "", "lang": "es"}, {"name": "X", "lang": "fr"}]) == "X"
    assert preferred_name([]) is None


def test_inverted_index_from_text():
    assert inverted_index_json("de la casa de") == '{"de":[0,3],"la":[1],"casa":[2]}'
    assert inverted_index_json({}) is None


def test_provenance():
    srcs, last = provenance({"updated": [{"source": "scienti", "time": 10},
                                         {"source": "minciencias", "time": 20},
                                         {"source": "scienti", "time": 5}]})
    assert srcs == ["minciencias", "scienti"]
    assert last.timestamp() == 20

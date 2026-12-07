"""Casos de docs/esquema_relacional.md con documentos reales (antes → después)."""

import json
from datetime import date

from kahi_relational.schema import BY_NAME, TABLES
from kahi_relational.transform import MODULES, Emitter


def test_all_fixtures_emit_exact_schema_columns(docs):
    em = Emitter(strict=True)  # falla si una fila no trae exactamente las columnas del esquema
    for collection, items in docs.items():
        for d in items:
            MODULES[collection].transform(d, em)
    assert set(em.rows) <= set(BY_NAME)
    assert {t.name for t in TABLES} - set(em.rows) == {"topics"}  # topics se arma al final


def test_work_W1949639690(doc, run):
    em = run("works", doc("works", "W1949639690"))
    w = em.rows["works"][0]
    assert (w["work_id"], w["doi"], w["year_published"]) == ("W1949639690", None, 2005)
    assert (w["source_id"], w["source_name"]) == ("1692-3324",
                                                  "Revista Ingenierías Universidad de Medellín")
    assert (w["volume"], w["issue"], w["start_page"], w["end_page"]) == ("4", "7", "141", "151")
    assert (w["oa_status"], w["author_count"], w["primary_topic_id"]) == ("green", 4, "T10479")
    assert [(a["position"], a["person_id"]) for a in em.rows["work_authors"]] == [
        (1, "A5005461948"), (2, "A5041064641"), (3, "0000396362"), (4, "0000342599")]
    assert [(a["position"], a["affiliation_id"]) for a in em.rows["work_author_affiliations"]] \
        == [(1, "059yx9a68")]
    assert {(t["source"], t["lang"]) for t in em.rows["work_titles"]} == {("openalex", "es"),
                                                                          ("ciarp", "es")}
    primary = [t["topic_id"] for t in em.rows["work_topics"] if t["is_primary"]]
    assert primary == ["T10479"]
    assert em.topics["T10479"]["name"] == "Structural Behavior of Reinforced Concrete"


def test_abstract_stays_inverted_index(doc, run):
    em = run("works", doc("works", "W1949639690"))
    a = em.rows["work_abstracts"][0]
    assert (a["lang"], a["source"]) == ("es", "openalex")
    idx = json.loads(a["abstract_inverted_index"])
    assert idx["Resumen"] == [0] and idx["es:"] == [1] and idx["de"][:3] == [6, 9, 12]
    words = {p: w for w, ps in idx.items() for p in ps}
    text = " ".join(words[p] for p in sorted(words))
    assert text.startswith("Resumen es: Para simular el comportamiento de paneles prefabricados "
                           "de pared delgada de ferrocemento,")


def test_external_id_object_work_10_0000_00(doc, run):
    em = run("works", doc("works", "10.0000/00"))
    ids = {(r["source"], r["id"]): r["id_parts"] for r in em.rows["work_external_ids"]}
    assert ids[("scienti", "COD_PRODUCTO=20;COD_RH=0000038740")] == {
        "COD_PRODUCTO": "20", "COD_RH": "0000038740"}


def test_doi_and_reference_ids(doc, run):
    em = run("works", doc("works", "10.1037/xge0000585"))
    assert em.rows["works"][0]["doi"] == "10.1037/xge0000585"
    refs = {r["referenced_id"] for r in em.rows["work_references"]}
    assert "W1492375252" in refs
    assert all(not r.startswith("https://") for r in refs)
    openalex = [r["id"] for r in em.rows["work_external_ids"] if r["source"] == "openalex"]
    assert openalex and all(i.startswith("W") for i in openalex)


def test_minciencias_measurements_and_rights(doc, run):
    em = run("works", doc("works", "10.0001/756"))
    m = em.rows["work_minciencias_measurements"]
    assert m and all(r["convocatoria"] for r in m)
    assert em.rows["work_rights"]


def test_publisher_object_or_text(doc, run):
    s = run("sources", doc("sources", "1580-0261")).rows["sources"][0]
    assert s["publisher_name"].startswith("University of Ljubljana Press")
    assert (s["publisher_country_code"], s["publisher_id"]) == ("SI", None)
    s = run("sources", doc("sources", "2799-7898")).rows["sources"][0]
    assert (s["publisher_name"], s["publisher_country_code"], s["publisher_id"]) == (None,) * 3


def test_source_topics(doc, run):
    em = run("sources", doc("sources", "2318-8081"))
    kinds = {r["kind"] for r in em.rows["source_topics"]}
    assert kinds == {"topic", "all_topics"}


def test_affiliation_status_object_or_text(doc, run):
    a = run("affiliations", doc("affiliations", "COL0000407")).rows["affiliations"][0]
    assert (a["status"], a["status_source"]) == ("activo", "minciencias")
    a = run("affiliations", doc("affiliations", "02d439m40")).rows["affiliations"][0]
    assert (a["status"], a["status_source"]) == ("active", None)


def test_affiliation_subjects_without_id_keep_code_or_name(doc, run):
    em = run("affiliations", doc("affiliations", "COL0000407"))
    subj = {(r["scheme"], r["subject_id"], r["name"]) for r in em.rows["affiliation_subjects"]}
    assert ("OCDE", "3C05", "Salud Pública") in subj  # código tomado de external_ids
    assert ("scienti", "", "Micronutrientes") in subj  # sin código: queda el nombre
    assert not em.dropped


def test_unknown_date_is_null(doc, run):
    em = run("person", doc("person", "0001497861"))
    aff = [r for r in em.rows["person_affiliations"] if r["affiliation_id"] == "00jb9vg53"][0]
    assert (aff["start_date"], aff["end_date"]) == (date(2018, 1, 2), None)


def test_sex_only_from_open_sources(doc, run):
    # 6aefd9055e00d0d45e84c204: sexo registrado, pero su única fuente es staff → NULL
    d = doc("person", "6aefd9055e00d0d45e84c204")
    assert d["sex"] and {u["source"] for u in d["updated"]} == {"staff"}
    em = run("person", d)
    assert em.rows["person"][0]["sex"] is None
    assert em.notes[("person", "sexo_omitido_fuente_no_abierta")] == 1
    # con CvLAC entre sus fuentes se publica
    d["updated"].append({"source": "scienti", "time": 1})
    assert run("person", d).rows["person"][0]["sex"] == d["sex"]


def test_person_id_whitelist(doc, run):
    d = doc("person", "0001497861")
    d["external_ids"].append({"source": "Cédula de Ciudadanía", "id": "SINTETICO"})
    em = run("person", d)
    assert all(r["source"] != "Cédula de Ciudadanía" for r in em.rows["person_external_ids"])
    assert em.dropped[("person_external_ids", "fuente_no_permitida:Cédula de Ciudadanía")] == 1


def test_failed_document_is_rolled_back(doc):
    em = Emitter()
    MODULES["works"].transform(doc("works", "W1949639690"), em)
    n = {t: len(r) for t, r in em.rows.items()}
    cp = em.checkpoint()
    MODULES["works"].transform(doc("works", "10.0000/00"), em)
    em.rollback(cp)
    assert {t: len(r) for t, r in em.rows.items() if r} == n

"""person → person y sus 6 tablas hijas."""

from ..normalize import (citations_by_source, id_str, provenance, str_list, to_date, to_int,
                         to_str, to_uint)
from . import common as c

# Datos personales y campos internos: no se leen de Mongo.
PROJECTION = {"birthdate": 0, "age": 0, "birthplace": 0, "marital_status": 0, "_id_old": 0,
              "related_works": 0, "keywords": 0}

# Lista blanca de fuentes de ids de personas. Otra fuente (p. ej. "Cédula de Ciudadanía") se descarta.
PERSON_ID_SOURCES = {"orcid", "openalex", "observed_orcids", "scienti", "scholar", "linkedin",
                     "researchgate", "scopus"}

# El sexo se publica solo si la persona viene de fuentes abiertas (CvLAC/Minciencias).
SEX_SOURCES = {"scienti", "minciencias"}


def transform(doc, em):
    pid = id_str(doc.get("_id"))
    data_sources, updated_at = provenance(doc)
    raw_sex = to_str(doc.get("sex"))
    sex = raw_sex if SEX_SOURCES.intersection(data_sources) else None
    if raw_sex and sex is None:
        em.note("person", "sexo_omitido_fuente_no_abierta")
    cites = citations_by_source(doc)
    c_openalex = to_uint(doc.get("citations_count_openalex"), 2 ** 64 - 1)
    topic_id, topic_score = c.topics(em, "person", pid, doc)

    em.add("person",
           person_id=pid, full_name=to_str(doc.get("full_name")) or "",
           first_names=" ".join(str_list(doc.get("first_names"))),
           last_names=" ".join(str_list(doc.get("last_names"))),
           initials=to_str(doc.get("initials")), aliases=str_list(doc.get("aliases")), sex=sex,
           h_index=to_uint(doc.get("h_index")), h5_index=to_uint(doc.get("h5_index")),
           products_count=to_uint(doc.get("products_count")),
           citations_count_openalex=c_openalex if c_openalex is not None
           else cites.get("openalex"),
           citations_count_scholar=cites.get("scholar"),
           primary_topic_id=topic_id, primary_topic_score=topic_score,
           data_sources=data_sources, updated_at=updated_at)

    _affiliations(em, pid, doc)
    c.external_ids(em, "person", pid, doc, allowed=PERSON_ID_SOURCES)
    _degrees(em, pid, doc)
    _rankings(em, pid, doc)
    c.subjects(em, "person", pid, doc)


def _affiliations(em, pid, doc):
    table = "person_affiliations"
    u = c._Unique(em, table)
    for a in c._items(doc, "affiliations"):
        aid = id_str(a.get("id"))
        if aid is None:
            em.drop(table, "vacio")
            continue
        row = dict(person_id=pid, affiliation_id=aid, affiliation_name=to_str(a.get("name")),
                   position=to_str(a.get("position")), start_date=to_date(a.get("start_date")),
                   end_date=to_date(a.get("end_date")))
        if not u.first(tuple(row.values())):
            continue
        years = {to_int(y, 0, 65535) for y in a.get("years") or [] if not isinstance(y, dict)}
        em.add(table, years=sorted(y for y in years if y is not None), **row)


def _degrees(em, pid, doc):
    table = "person_degrees"
    u = c._Unique(em, table)
    for d in c._items(doc, "degrees"):
        degree = to_str(d.get("degree"))
        if degree is None:
            em.drop(table, "vacio")
            continue
        row = dict(person_id=pid, degree=degree, date=to_date(d.get("date")),
                   source=to_str(d.get("source")) or "")
        if u.first(tuple(row.values())):
            em.add(table, **row)


def _rankings(em, pid, doc):
    table = "person_rankings"
    u = c._Unique(em, table)
    for r in c._items(doc, "ranking"):
        row = dict(person_id=pid, source=to_str(r.get("source")) or "", rank=to_str(r.get("rank")),
                   rank_code=to_str(r.get("id")), rank_order=to_int(r.get("order")),
                   date=to_date(r.get("date")))
        if u.first(tuple(row.values())):
            em.add(table, **row)

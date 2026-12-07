"""affiliations → affiliations y sus 9 tablas hijas (instituciones, grupos, facultades…)."""

from ..normalize import (citations_by_source, id_str, preferred_name, provenance, str_list,
                         to_bool, to_date, to_float, to_int, to_str, to_uint, to_year)
from . import common as c

PROJECTION = {"campuses": 0, "citation_count": 0}

_ADDRESS_FIELDS = ("city", "city_code", "state", "state_code", "country", "country_code",
                   "postcode")


def _status(doc):
    """status[0]: texto ("active") u objeto ({"source": "minciencias", "status": "activo"})."""
    st = doc.get("status")
    first = st[0] if isinstance(st, list) and st else None
    if isinstance(first, dict):
        return to_str(first.get("status")), to_str(first.get("source"))
    return to_str(first), None


def transform(doc, em):
    aid = id_str(doc.get("_id"))
    status, status_source = _status(doc)
    cites = citations_by_source(doc)
    c_openalex = to_uint(doc.get("citations_count_openalex"), 2 ** 64 - 1)
    data_sources, updated_at = provenance(doc)

    em.add("affiliations",
           affiliation_id=aid, name=preferred_name(doc.get("names")),
           year_established=to_year(doc.get("year_established")),
           status=status, status_source=status_source,
           abbreviations=str_list(doc.get("abbreviations")), aliases=str_list(doc.get("aliases")),
           h_index=to_uint(doc.get("h_index")), h5_index=to_uint(doc.get("h5_index")),
           products_count=to_uint(doc.get("products_count")),
           citations_count_openalex=c_openalex if c_openalex is not None
           else cites.get("openalex"),
           citations_count_scholar=cites.get("scholar"),
           data_sources=data_sources, updated_at=updated_at)

    _names(em, aid, doc)
    _types(em, aid, doc)
    _addresses(em, aid, doc)
    c.external_ids(em, "affiliation", aid, doc, parts=False)
    c.external_urls(em, "affiliation", aid, doc)
    _relations(em, aid, doc)
    _rankings(em, aid, doc)
    c.subjects(em, "affiliation", aid, doc)
    _descriptions(em, aid, doc)


def _names(em, aid, doc):
    table = "affiliation_names"
    u = c._Unique(em, table)
    for n in c._items(doc, "names"):
        name = to_str(n.get("name"))
        if name is None:
            em.drop(table, "vacio")
            continue
        row = dict(affiliation_id=aid, name=name, lang=to_str(n.get("lang")) or "",
                   source=to_str(n.get("source")) or "")
        if u.first(tuple(row.values())):
            em.add(table, **row)


def _types(em, aid, doc):
    table = "affiliation_types"
    u = c._Unique(em, table)
    for t in c._items(doc, "types"):
        typ = to_str(t.get("type"))
        if typ is None:
            em.drop(table, "vacio")
            continue
        source = to_str(t.get("source")) or ""
        if u.first((source, typ)):
            em.add(table, affiliation_id=aid, source=source, type=typ)


def _addresses(em, aid, doc):
    table = "affiliation_addresses"
    u = c._Unique(em, table)
    for a in c._items(doc, "addresses"):
        row = dict(affiliation_id=aid, lat=to_float(a.get("lat")), lng=to_float(a.get("lng")),
                   **{f: to_str(a.get(f)) for f in _ADDRESS_FIELDS})
        if u.first(tuple(sorted(row.items(), key=lambda kv: kv[0]))):
            em.add(table, **row)


def _relations(em, aid, doc):
    table = "affiliation_relations"
    u = c._Unique(em, table)
    for r in c._items(doc, "relations"):
        rid = id_str(r.get("id"))
        if rid is None:
            em.drop(table, "vacio")
            continue
        if u.first(rid):
            em.add(table, affiliation_id=aid, related_id=rid, related_name=to_str(r.get("name")))


def _rankings(em, aid, doc):
    table = "affiliation_rankings"
    u = c._Unique(em, table)
    for r in c._items(doc, "ranking"):
        # Las acreditaciones traen "sources" en vez de "source".
        row = dict(affiliation_id=aid,
                   source=to_str(r.get("source")) or to_str(r.get("sources")) or "",
                   rank=to_str(r.get("rank")), rank_order=to_int(r.get("order")),
                   date=to_date(r.get("date")), from_date=to_date(r.get("from_date")),
                   to_date=to_date(r.get("to_date")), status=to_bool(r.get("status")),
                   accreditation_resolution=to_str(r.get("accreditation_resolution")))
        if u.first(tuple(row.values())):
            em.add(table, **row)


def _descriptions(em, aid, doc):
    """description[].description: {TXT_OBJETIVOS: texto, …} → una fila por campo."""
    table = "affiliation_descriptions"
    u = c._Unique(em, table)
    for d in c._items(doc, "description"):
        source = to_str(d.get("source")) or ""
        desc = d.get("description")
        fields = desc.items() if isinstance(desc, dict) else [("description", desc)]
        for field, text in fields:
            text = to_str(text)
            if text is None:
                continue
            if u.first((source, field, text)):
                em.add(table, affiliation_id=aid, source=source, field=str(field), text=text)

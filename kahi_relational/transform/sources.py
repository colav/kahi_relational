"""sources → sources y sus 8 tablas hijas (revistas y otras fuentes de publicación)."""

from ..normalize import (citations_by_source, id_str, norm_openalex, preferred_name, provenance,
                         str_list, to_bool, to_date, to_float, to_int, to_str, to_uint, to_year)
from . import common as c

PROJECTION = {"citation_count": 0, "addresses": 0, "relations": 0, "works_count_result": 0,
              "topics_threshold": 0}


def _any_true(items, key):
    vals = [x.get(key) for x in items if isinstance(x.get(key), bool)]
    return any(vals) if vals else None


def transform(doc, em):
    sid = id_str(doc.get("_id"))
    pub = doc.get("publisher")
    if isinstance(pub, dict):
        publisher = (id_str(pub.get("id")), to_str(pub.get("name")), to_str(pub.get("country_code")))
    else:
        publisher = (None, to_str(pub), None)
    oas = c.obj(doc.get("open_access_status"))
    oa_items = c._items(doc, "open_access")
    apc, copyright_, waiver = (c.obj(doc.get(k)) for k in ("apc", "copyright", "waiver"))
    data_sources, updated_at = provenance(doc)

    em.add("sources",
           source_id=sid, name=preferred_name(doc.get("names")),
           publisher_id=publisher[0], publisher_name=publisher[1],
           publisher_country_code=publisher[2],
           oa_status=to_str(oas.get("value")), oa_status_source=to_str(oas.get("source")),
           is_open_access=_any_true(oa_items, "is_open_access"),
           is_diamond=_any_true(oa_items, "open_access_diamond"),
           open_access_start_year=to_year(doc.get("open_access_start_year")),
           apc_usd=to_float(apc.get("apc_usd")), apc_charges=to_float(apc.get("charges")),
           apc_currency=to_str(apc.get("currency")),
           publication_time_weeks=to_uint(doc.get("publication_time_weeks")),
           plagiarism_detection=to_bool(doc.get("plagiarism_detection")),
           copyright_author_retains=to_bool(copyright_.get("author_retains")),
           copyright_url=to_str(copyright_.get("url")),
           has_waiver=to_bool(waiver.get("has_waiver")), waiver_url=to_str(waiver.get("url")),
           scimago_best_quartile=to_str(doc.get("scimago_best_quartile")),
           products_count=to_uint(doc.get("products_count")),
           works_count=to_uint(doc.get("works_count")),
           global_products_count=to_uint(doc.get("global_products_count")),
           global_citations_count=to_uint(doc.get("global_citations_count"), 2 ** 64 - 1),
           citations_count_openalex=citations_by_source(doc).get("openalex"),
           keywords=str_list(doc.get("keywords")), languages=str_list(doc.get("languages")),
           review_processes=str_list(doc.get("review_processes")),
           abbreviations=str_list(doc.get("abbreviations")),
           data_sources=data_sources, updated_at=updated_at)

    _names(em, sid, doc)
    _types(em, sid, doc)
    c.external_ids(em, "source", sid, doc, parts=False)
    c.external_urls(em, "source", sid, doc)
    _rankings(em, sid, doc)
    _topics(em, sid, doc)
    c.subjects(em, "source", sid, doc)
    _licenses(em, sid, doc)


def _names(em, sid, doc):
    table = "source_names"
    u = c._Unique(em, table)
    for n in c._items(doc, "names"):
        name = to_str(n.get("name"))
        if name is None:
            em.drop(table, "vacio")
            continue
        row = dict(source_id=sid, name=name, lang=to_str(n.get("lang")) or "",
                   source=to_str(n.get("source")) or "")
        if u.first(tuple(row.values())):
            em.add(table, **row)


def _types(em, sid, doc):
    table = "source_types"
    u = c._Unique(em, table)
    for t in c._items(doc, "types"):
        typ = to_str(t.get("type"))
        if typ is None:
            em.drop(table, "vacio")
            continue
        source = to_str(t.get("source")) or ""
        if u.first((source, typ)):
            em.add(table, source_id=sid, source=source, type=typ)


def _rankings(em, sid, doc):
    table = "source_rankings"
    u = c._Unique(em, table)
    for r in c._items(doc, "ranking"):
        row = dict(source_id=sid, source=to_str(r.get("source")) or "",
                   category_name=to_str(r.get("category_name")), rank=to_str(r.get("rank")),
                   rank_order=to_int(r.get("order")), from_date=to_date(r.get("from_date")),
                   to_date=to_date(r.get("to_date")), issn=to_str(r.get("issn")))
        if u.first(tuple(row.values())):
            em.add(table, **row)


def _topics(em, sid, doc):
    """topics[] (kind='topic') y all_topics[] con su conteo de obras (kind='all_topics')."""
    table = "source_topics"
    u = c._Unique(em, table)
    entries = [(t, None, "topic") for t in c._items(doc, "topics")]
    entries += [(c.obj(a.get("topic")) or {"id": a.get("_id")}, a.get("count"), "all_topics")
                for a in c._items(doc, "all_topics")]
    for t, count, kind in entries:
        tid = em.register_topic(t) or norm_openalex(t.get("id"))
        if tid is None:
            em.drop(table, "vacio")
            continue
        if u.first((tid, kind)):
            em.add(table, source_id=sid, topic_id=tid, score=to_float(t.get("score")),
                   works_count=to_uint(count), kind=kind)


def _licenses(em, sid, doc):
    table = "source_licenses"
    u = c._Unique(em, table)
    for lic in c._items(doc, "licenses"):
        row = dict(source_id=sid, type=to_str(lic.get("type")), url=to_str(lic.get("url")),
                   by=to_bool(lic.get("BY")), nc=to_bool(lic.get("NC")),
                   nd=to_bool(lic.get("ND")), sa=to_bool(lic.get("SA")))
        if u.first(tuple(row.values())):
            em.add(table, **row)

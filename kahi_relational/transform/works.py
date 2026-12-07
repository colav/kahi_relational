"""works → works y sus 15 tablas hijas."""

from ..normalize import (citations_by_source, id_str, norm_doi, norm_openalex, provenance,
                         str_list, to_bool, to_date, to_float, to_int, to_str, to_uint, to_year)
from . import common as c

# Campos que no se publican: no se leen de Mongo (auditoría interna, derivables y copias de otras
# colecciones). Ver "Campos excluidos" en docs/esquema_relacional.md.
PROJECTION = {
    "bibliographic_info.scienti": 0, "bibliographic_info.bibtex": 0,
    "bibliographic_info.minciencias.link": 0, "bibliographic_info.minciencias.links": 0,
    "bibliographic_info.minciencias.scraping_type_catalog": 0,
    "citations": 0, "cited_by_api_url": 0,
    "authors.external_ids": 0, "authors.ranking": 0, "authors.first_names": 0,
    "authors.last_names": 0, "authors.sex": 0,
    "authors.affiliations.addresses": 0, "authors.affiliations.external_ids": 0,
    "authors.affiliations.external_urls": 0, "authors.affiliations.names": 0,
    "authors.affiliations.relations": 0, "authors.affiliations.ranking": 0,
    "authors.affiliations.types": 0, "authors.affiliations.years": 0,
    "source.updated": 0, "source.names": 0, "source.external_ids": 0, "source.external_urls": 0,
    "source.apc": 0, "source.ranking": 0, "source.types": 0, "source.publisher": 0,
    "groups.ranking": 0, "groups.citations_count": 0, "groups.types": 0,
}

_MEASUREMENT_FIELDS = ("owner_id", "group_id", "convocatoria_id", "convocatoria", "product_class",
                       "typology", "category", "measurement_type", "type_code", "reported_title")


def transform(doc, em):
    wid = id_str(doc.get("_id"))
    bib = c.obj(doc.get("bibliographic_info"))
    oa = c.obj(doc.get("open_access"))
    oas = c.obj(oa.get("open_access_status"))
    apc = c.obj(doc.get("apc"))
    apc_list, apc_paid = c.obj(apc.get("list")), c.obj(apc.get("paid"))
    src = c.obj(doc.get("source"))
    pub = bib.get("publisher")
    cites = citations_by_source(doc)
    c_openalex = to_uint(doc.get("citations_count_openalex"))
    if c_openalex is None:
        c_openalex = cites.get("openalex")
    topic_id, topic_score = c.topics(em, "work", wid, doc)
    data_sources, updated_at = provenance(doc)

    em.add("works",
           work_id=wid, doi=norm_doi(doc.get("doi")),
           year_published=to_year(doc.get("year_published")),
           date_published=to_date(doc.get("date_published")),
           source_id=id_str(src.get("id")), source_name=to_str(src.get("name")),
           volume=to_str(bib.get("volume")), issue=to_str(bib.get("issue")),
           start_page=to_str(bib.get("start_page")), end_page=to_str(bib.get("end_page")),
           pages=to_str(bib.get("pages")), book_title=to_str(bib.get("book_title")),
           publication_place=to_str(bib.get("publication_place")),
           publisher_name=to_str(pub.get("name")) if isinstance(pub, dict) else to_str(pub),
           dissemination_medium=to_str(bib.get("dissemination_medium")),
           is_open_access=to_bool(oa.get("is_open_access")),
           oa_status=to_str(oas.get("value")), oa_status_source=to_str(oas.get("source")),
           oa_url=to_str(oa.get("url")),
           has_repository_fulltext=to_bool(oa.get("has_repository_fulltext")),
           apc_list_value=to_float(apc_list.get("value")),
           apc_list_currency=to_str(apc_list.get("currency")),
           apc_list_value_usd=to_float(apc_list.get("value_usd")),
           apc_paid_value=to_float(apc_paid.get("value")),
           apc_paid_currency=to_str(apc_paid.get("currency")),
           apc_paid_value_usd=to_float(apc_paid.get("value_usd")),
           author_count=to_uint(doc.get("author_count")) or 0,
           references_count=to_uint(doc.get("references_count")),
           citations_count_openalex=c_openalex if c_openalex is None or c_openalex < 2 ** 32
           else None,
           citations_count_scholar=cites.get("scholar"),
           primary_topic_id=topic_id, primary_topic_score=topic_score,
           is_thesis=to_bool(doc.get("thesis")), keywords=str_list(doc.get("keywords")),
           data_sources=data_sources, updated_at=updated_at)

    c.titles(em, "work", wid, doc)
    c.abstracts(em, "work", wid, doc)
    c.types(em, "work", wid, doc)
    c.external_ids(em, "work", wid, doc)
    _external_urls(em, wid, doc)
    c.authors(em, "work", wid, doc)
    c.groups(em, "work", wid, doc)
    c.subjects(em, "work", wid, doc)
    _references(em, wid, doc)
    _citations_by_year(em, wid, doc)
    c.rankings(em, "work", wid, doc)
    _rights(em, wid, doc)
    _minciencias(em, wid, c.obj(bib.get("minciencias")))


def _external_urls(em, wid, doc):
    table = "work_external_urls"
    u = c._Unique(em, table)
    for x in c._items(doc, "external_urls"):
        url = to_str(x.get("url"))
        if url is None:
            em.drop(table, "vacio")
            continue
        source = to_str(x.get("source")) or ""
        if not u.first((source, url)):
            continue
        ref = c.obj(x.get("source_ref"))
        em.add(table, work_id=wid, source=source, url=url, repository_url=to_str(ref.get("url")),
               repository_affiliation_id=id_str(c.obj(ref.get("affiliation")).get("id")))


def _references(em, wid, doc):
    table = "work_references"
    u = c._Unique(em, table)
    for r in c._items(doc, "references"):
        source = to_str(r.get("source")) or ""
        rid = norm_doi(r.get("id")) if source == "doi" else norm_openalex(r.get("id"))
        if rid is None:
            em.drop(table, "vacio")
            continue
        if u.first((rid, source)):
            em.add(table, work_id=wid, referenced_id=rid, source=source)


def _citations_by_year(em, wid, doc):
    table = "work_citations_by_year"
    u = c._Unique(em, table)
    for x in c._items(doc, "citations_by_year"):
        year, count = to_int(x.get("year"), 0, 65535), to_uint(x.get("cited_by_count"))
        if year is None or count is None:
            em.drop(table, "vacio")
            continue
        if u.first(year):
            em.add(table, work_id=wid, year=year, cited_by_count=count)


def _rights(em, wid, doc):
    table = "work_rights"
    u = c._Unique(em, table)
    for x in c._items(doc, "rights"):
        rights = to_str(x.get("rights"))
        if rights is None:
            em.drop(table, "vacio")
            continue
        source = to_str(x.get("source")) or ""
        if u.first((source, rights)):
            em.add(table, work_id=wid, source=source, rights=rights)


def _minciencias(em, wid, m):
    """Mediciones de Minciencias: measured_products[].measurements[] y measurements[]."""
    table = "work_minciencias_measurements"
    u = c._Unique(em, table)
    pairs = [(to_str(p.get("product_id")), ms) for p in c._items(m, "measured_products")
             for ms in c._items(p, "measurements")]
    pairs += [(None, ms) for ms in c._items(m, "measurements")]
    for product_id, ms in pairs:
        row = dict(work_id=wid, product_id=product_id,
                   convocatoria_date=to_date(ms.get("convocatoria_date")),
                   presentation_year=to_year(ms.get("presentation_year")),
                   presentation_date=to_date(ms.get("presentation_date")),
                   **{f: to_str(ms.get(f)) for f in _MEASUREMENT_FIELDS})
        if u.first(tuple(sorted(row.items(), key=lambda kv: kv[0]))):
            em.add(table, **row)

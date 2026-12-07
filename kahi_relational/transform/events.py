"""events → events y sus 7 tablas hijas."""

from ..normalize import id_str, provenance, to_str, to_uint
from . import common as c

PROJECTION = {"date_held": 0, "year_held": 0, "external_urls": 0,
              "authors.affiliations.types": 0, "authors.affiliations.years": 0}


def transform(doc, em):
    eid = id_str(doc.get("_id"))
    data_sources, updated_at = provenance(doc)
    em.add("events", event_id=eid, abstract=to_str(doc.get("abstract")),
           author_count=to_uint(doc.get("author_count")) or 0,
           data_sources=data_sources, updated_at=updated_at)
    c.titles(em, "event", eid, doc)
    c.authors(em, "event", eid, doc)
    c.groups(em, "event", eid, doc)
    c.types(em, "event", eid, doc)
    c.external_ids(em, "event", eid, doc)
    c.rankings(em, "event", eid, doc)

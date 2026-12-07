"""projects → projects y sus 9 tablas hijas."""

from ..normalize import id_str, provenance, to_date, to_str, to_uint, to_year
from . import common as c

PROJECTION = {"topic_text": 0, "authors.affiliations.types": 0, "authors.affiliations.years": 0,
              "groups.types": 0}


def transform(doc, em):
    pid = id_str(doc.get("_id"))
    topic_id, topic_score = c.topics(em, "project", pid, doc)
    data_sources, updated_at = provenance(doc)
    em.add("projects",
           project_id=pid, abstract=to_str(doc.get("abstract")),
           date_init=to_date(doc.get("date_init")), date_end=to_date(doc.get("date_end")),
           year_init=to_year(doc.get("year_init")), year_end=to_year(doc.get("year_end")),
           author_count=to_uint(doc.get("author_count")) or 0,
           primary_topic_id=topic_id, primary_topic_score=topic_score,
           data_sources=data_sources, updated_at=updated_at)
    c.titles(em, "project", pid, doc)
    c.authors(em, "project", pid, doc)
    c.groups(em, "project", pid, doc)
    c.types(em, "project", pid, doc)
    c.external_ids(em, "project", pid, doc)
    c.external_urls(em, "project", pid, doc)
    c.rankings(em, "project", pid, doc)

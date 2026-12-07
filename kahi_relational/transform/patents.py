"""patents → patents y sus 11 tablas hijas."""

from ..normalize import id_str, provenance, to_date, to_str, to_uint, to_year
from . import common as c

PROJECTION = {"authors.affiliations.types": 0, "authors.affiliations.years": 0,
              "authors.affiliations.relations": 0}


def transform(doc, em):
    pid = id_str(doc.get("_id"))
    topic_id, topic_score = c.topics(em, "patent", pid, doc)
    data_sources, updated_at = provenance(doc)
    em.add("patents",
           patent_id=pid, jurisdiction=to_str(doc.get("jurisdiction")),
           date_filed=to_date(doc.get("date_filed")), year_filed=to_year(doc.get("year_filed")),
           date_published=to_date(doc.get("date_published")),
           year_published=to_year(doc.get("year_published")),
           author_count=to_uint(doc.get("author_count")) or 0,
           primary_topic_id=topic_id, primary_topic_score=topic_score,
           data_sources=data_sources, updated_at=updated_at)
    _applicants(em, pid, doc)
    c.titles(em, "patent", pid, doc)
    c.abstracts(em, "patent", pid, doc)
    c.authors(em, "patent", pid, doc)
    c.groups(em, "patent", pid, doc)
    c.types(em, "patent", pid, doc)
    c.external_ids(em, "patent", pid, doc)
    c.external_urls(em, "patent", pid, doc)
    c.rankings(em, "patent", pid, doc)


def _applicants(em, pid, doc):
    """applicants[]: solicitantes; applicant_id puede faltar (persona o empresa sin id en Kahi)."""
    for pos, a in enumerate(c._items(doc, "applicants"), 1):
        types = {to_str(t.get("type")) for t in c._items(a, "types")}
        em.add("patent_applicants", patent_id=pid, position=pos, applicant_id=id_str(a.get("id")),
               name=to_str(a.get("name")), source=to_str(a.get("source")) or "",
               types=sorted(t for t in types if t))

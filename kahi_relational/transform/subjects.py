"""subjects → subjects y subject_external_ids (temas de OpenAlex con _id ObjectId)."""

from ..normalize import id_str, provenance, to_int, to_str
from . import common as c

PROJECTION = {"relations": 0, "abbreviations": 0}


def transform(doc, em):
    sid = id_str(doc.get("_id"))
    names, descs = c._items(doc, "names"), c._items(doc, "descriptions")
    name = next((n for n in names if to_str(n.get("name"))), {})
    desc = next((d for d in descs if to_str(d.get("description"))), {})
    urls = [to_str(u.get("url")) for u in c._items(doc, "external_urls")]
    data_sources, updated_at = provenance(doc)

    em.add("subjects",
           subject_id=sid, name=to_str(name.get("name")), lang=to_str(name.get("lang")),
           level=to_int(doc.get("level"), -32768, 32767),
           description=to_str(desc.get("description")), description_lang=to_str(desc.get("lang")),
           external_urls=[u for u in urls if u], data_sources=data_sources, updated_at=updated_at)
    c.external_ids(em, "subject", sid, doc, parts=False)

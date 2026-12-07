"""Emisor de filas y transformaciones compartidas entre colecciones."""

from collections import Counter, defaultdict

from ..normalize import (ext_id, id_str, inverted_index_json, norm_doi, norm_openalex, to_date,
                         to_float, to_int, to_str)
from ..schema import BY_NAME


class Emitter:
    """Acumula filas por tabla, descartes con motivo y la dimensión de temas.

    strict=True verifica que cada fila traiga exactamente las columnas del esquema (pruebas).
    """

    def __init__(self, strict=False):
        self.strict = strict
        self.rows = defaultdict(list)
        self.dropped = Counter()  # (tabla, motivo) -> n
        self.notes = Counter()  # (tabla, nota) -> n: datos conservados con observación
        self.topics = {}  # topic_id -> fila de la tabla topics

    def add(self, table, **row):
        if self.strict:
            expected = BY_NAME[table].column_names
            if sorted(row) != sorted(expected):
                missing = set(expected) - set(row)
                extra = set(row) - set(expected)
                raise ValueError(f"{table}: faltan {sorted(missing)}, sobran {sorted(extra)}")
        self.rows[table].append(row)

    def drop(self, table, reason, n=1):
        self.dropped[(table, reason)] += n

    def note(self, table, reason, n=1):
        self.notes[(table, reason)] += n

    def take_rows(self):
        rows, self.rows = self.rows, defaultdict(list)
        return rows

    def checkpoint(self):
        return {t: len(r) for t, r in self.rows.items()}

    def rollback(self, cp):
        """Quita las filas emitidas después del checkpoint (documento que falló a mitad)."""
        for t, r in self.rows.items():
            del r[cp.get(t, 0):]

    def register_topic(self, t):
        """Registra un tema de OpenAlex en la dimensión y devuelve su id normalizado."""
        if not isinstance(t, dict):
            return None
        tid = norm_openalex(t.get("id"))
        if not tid:
            return None

        def part(name):
            p = t.get(name) if isinstance(t.get(name), dict) else {}
            return norm_openalex(p.get("id")), to_str(p.get("display_name"))

        (sf_id, sf), (f_id, f), (d_id, d) = part("subfield"), part("field"), part("domain")
        row = dict(topic_id=tid, name=to_str(t.get("display_name")), subfield_id=sf_id,
                   subfield_name=sf, field_id=f_id, field_name=f, domain_id=d_id, domain_name=d)
        old = self.topics.get(tid)
        if old is None or _filled(row) > _filled(old):
            self.topics[tid] = row
        return tid


def _filled(row):
    return sum(v is not None for v in row.values())


def _items(doc, key):
    """Elementos tipo objeto de una lista del documento."""
    v = doc.get(key)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def obj(v):
    return v if isinstance(v, dict) else {}


class _Unique:
    """Descarta filas repetidas dentro de un mismo documento."""

    def __init__(self, em, table):
        self.em, self.table, self.seen = em, table, set()

    def first(self, key):
        if key in self.seen:
            self.em.drop(self.table, "duplicado")
            return False
        self.seen.add(key)
        return True


# --- Listas con la misma forma en varias colecciones -----------------------------------------

def titles(em, e, eid, doc):
    table = f"{e}_titles"
    u = _Unique(em, table)
    for t in _items(doc, "titles"):
        title = to_str(t.get("title"))
        if title is None:
            em.drop(table, "vacio")
            continue
        lang, source = to_str(t.get("lang")) or "", to_str(t.get("source")) or ""
        if u.first((title, lang, source)):
            em.add(table, **{f"{e}_id": eid, "title": title, "lang": lang, "source": source})


def abstracts(em, e, eid, doc):
    table = f"{e}_abstracts"
    u = _Unique(em, table)
    for a in _items(doc, "abstracts"):
        idx = inverted_index_json(a.get("abstract"))
        if idx is None:
            em.drop(table, "vacio")
            continue
        lang, source = to_str(a.get("lang")) or "", to_str(a.get("source")) or ""
        if u.first((idx, lang, source)):
            em.add(table, **{f"{e}_id": eid, "abstract_inverted_index": idx, "lang": lang,
                             "source": source})


def types(em, e, eid, doc):
    table = f"{e}_types"
    u = _Unique(em, table)
    for t in _items(doc, "types"):
        typ = to_str(t.get("type"))
        if typ is None:
            em.drop(table, "vacio")
            continue
        row = {f"{e}_id": eid, "source": to_str(t.get("source")) or "", "type": typ,
               "level": to_int(t.get("level"), -32768, 32767), "parent": to_str(t.get("parent")),
               "code": to_str(t.get("code")), "class": to_str(t.get("class"))}
        if u.first(tuple(row.values())):
            em.add(table, **row)


def external_ids(em, e, eid, doc, parts=True, allowed=None):
    table = f"{e}_external_ids"
    u = _Unique(em, table)
    for x in _items(doc, "external_ids"):
        source = to_str(x.get("source"))
        value, id_parts = ext_id(x.get("id"))
        if source is None or value is None:
            em.drop(table, "vacio")
            continue
        if allowed is not None and source not in allowed:
            em.drop(table, f"fuente_no_permitida:{source}")
            continue
        if source == "doi":
            value = norm_doi(value) or value
        elif source == "openalex":
            value = norm_openalex(value)
        if not u.first((source, value)):
            continue
        row = {f"{e}_id": eid, "source": source, "id": value}
        if parts:
            row["id_parts"] = id_parts
        em.add(table, **row)


def external_urls(em, e, eid, doc):
    table = f"{e}_external_urls"
    u = _Unique(em, table)
    for x in _items(doc, "external_urls"):
        url = to_str(x.get("url"))
        if url is None:
            em.drop(table, "vacio")
            continue
        source = to_str(x.get("source")) or ""
        if u.first((source, url)):
            em.add(table, **{f"{e}_id": eid, "source": source, "url": url})


def authors(em, e, eid, doc):
    """authors[] → <e>_authors y authors[].affiliations[] → <e>_author_affiliations."""
    t_auth, t_aff = f"{e}_authors", f"{e}_author_affiliations"
    u = _Unique(em, t_aff)
    for pos, a in enumerate(_items(doc, "authors"), 1):
        pid = id_str(a.get("id")) or ""
        if not pid:
            em.note(t_auth, "autor_sin_id")
        em.add(t_auth, **{f"{e}_id": eid, "position": pos, "person_id": pid,
                          "full_name": to_str(a.get("full_name")) or "",
                          "role": to_str(a.get("type"))})
        for af in _items(a, "affiliations"):
            aid = id_str(af.get("id"))
            if aid is None:
                em.drop(t_aff, "afiliacion_sin_id")
                continue
            if u.first((pos, aid)):
                em.add(t_aff, **{f"{e}_id": eid, "position": pos, "person_id": pid,
                                 "affiliation_id": aid,
                                 "affiliation_name": to_str(af.get("name"))})


def groups(em, e, eid, doc):
    table = f"{e}_groups"
    u = _Unique(em, table)
    for g in _items(doc, "groups"):
        gid = id_str(g.get("id"))
        if gid is None:
            em.drop(table, "vacio")
            continue
        if u.first(gid):
            em.add(table, **{f"{e}_id": eid, "group_id": gid})


def rankings(em, e, eid, doc):
    table = f"{e}_rankings"
    u = _Unique(em, table)
    for r in _items(doc, "ranking"):
        row = {f"{e}_id": eid, "source": to_str(r.get("source")) or "",
               "rank": to_str(r.get("rank")), "level": to_int(r.get("level"), -32768, 32767),
               "date": to_date(r.get("date"))}
        if u.first(tuple(row.values())):
            em.add(table, **row)


def topics(em, e, eid, doc):
    """topics[] y primary_topic → <e>_topics. Devuelve (primary_topic_id, primary_topic_score)."""
    table = f"{e}_topics"
    primary = obj(doc.get("primary_topic"))
    pid = em.register_topic(primary)
    pscore = to_float(primary.get("score")) if pid else None
    seen = set()
    for t in _items(doc, "topics"):
        tid = em.register_topic(t)
        if tid is None:
            em.drop(table, "vacio")
            continue
        if tid in seen:
            em.drop(table, "duplicado")
            continue
        seen.add(tid)
        em.add(table, **{f"{e}_id": eid, "topic_id": tid, "score": to_float(t.get("score")),
                         "is_primary": tid == pid})
    if pid and pid not in seen:
        em.add(table, **{f"{e}_id": eid, "topic_id": pid, "score": pscore, "is_primary": True})
    return pid, pscore


def subjects(em, e, eid, doc):
    """subjects[].subjects[] → <e>_subjects, con el vocabulario (subjects[].source) en scheme.

    En works el id es el ObjectId del tema en `subjects`. En person, affiliations y sources el id
    viene vacío: el código está en external_ids (OCDE "3C05", LCC "PA") o no hay código y solo
    queda el nombre (minciencias, scienti, scimago); entonces subject_id = "".
    """
    table = f"{e}_subjects"
    u = _Unique(em, table)
    for block in _items(doc, "subjects"):
        scheme = to_str(block.get("source")) or ""
        for s in _items(block, "subjects"):
            sid = id_str(s.get("id"))
            if sid is None:
                sid = next((to_str(x.get("id")) for x in _items(s, "external_ids")
                            if to_str(x.get("id"))), None)
            name = to_str(s.get("name"))
            if sid is None and name is None:
                em.drop(table, "vacio")
                continue
            if u.first((scheme, sid, name)):
                em.add(table, **{f"{e}_id": eid, "scheme": scheme, "subject_id": sid or "",
                                 "name": name, "level": to_int(s.get("level"), -32768, 32767)})

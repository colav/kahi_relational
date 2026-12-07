"""Conversión de valores de Kahi (Mongo) a valores de columna de ClickHouse.

Reglas en docs/esquema_relacional.md, sección "Convenciones".
"""

import json
import math
import re
from datetime import date, datetime, timezone

from bson import ObjectId

DATE_MIN = date(1900, 1, 1)
DATE_MAX = date(2299, 12, 31)
DATETIME_MAX = 4294967295  # límite de DateTime en ClickHouse (2106)
_NUMERIC = re.compile(r"-?\d+(\.\d+)?")
_DOI_PREFIX = re.compile(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)
_OPENALEX_PREFIX = "https://openalex.org/"


def _number(v):
    """Número desde int, float o texto numérico; None si no lo es."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return None if isinstance(v, float) and not math.isfinite(v) else v
    if isinstance(v, str) and _NUMERIC.fullmatch(v.strip()):
        return float(v) if "." in v else int(v)
    return None


def to_date(v):
    """Segundos Unix → date en UTC. -1 (desconocida) o fuera de 1900–2299 → None."""
    if isinstance(v, datetime):
        d = v.date()
    else:
        n = _number(v)
        if n is None or n == -1:
            return None
        try:
            d = datetime.fromtimestamp(n, tz=timezone.utc).date()
        except (OverflowError, OSError, ValueError):
            return None
    return d if DATE_MIN <= d <= DATE_MAX else None


def to_datetime(v):
    n = _number(v)
    if n is None or n < 0 or n > DATETIME_MAX:
        return None
    return datetime.fromtimestamp(n, tz=timezone.utc)


def to_int(v, lo=-(2 ** 31), hi=2 ** 31 - 1):
    n = _number(v)
    if n is None:
        return None
    n = int(n)
    return n if lo <= n <= hi else None


def to_uint(v, hi=2 ** 32 - 1):
    return to_int(v, 0, hi)


def to_year(v):
    return to_int(v, -32768, 32767)


def to_float(v):
    n = _number(v)
    return None if n is None else float(n)


def to_bool(v):
    return v if isinstance(v, bool) else None


def to_str(v):
    """Texto o None. Vacío → None. Números e ids → texto."""
    if v is None or isinstance(v, (dict, list)):
        return None
    if isinstance(v, bool):
        return "true" if v else "false"
    s = str(v)
    return s if s.strip() else None


def id_str(v):
    if isinstance(v, ObjectId):
        return str(v)
    return to_str(v)


def norm_doi(v):
    s = to_str(v)
    if s is None:
        return None
    s = _DOI_PREFIX.sub("", s.strip()).lower()
    return s or None


def norm_openalex(v):
    """https://openalex.org/T10479 → T10479; …/subfields/1800 → 1800. Otros valores, igual."""
    s = to_str(v)
    if s is None:
        return None
    if s.startswith(_OPENALEX_PREFIX):
        return s.rstrip("/").rsplit("/", 1)[-1]
    return s


def ext_id(v):
    """Id externo texto u objeto → (id, id_parts).

    {"COD_RH": "0000038740", "COD_PRODUCTO": "20"} → ("COD_PRODUCTO=20;COD_RH=0000038740", {...})
    """
    if isinstance(v, dict):
        parts = {str(k): str(x) for k, x in sorted(v.items()) if x is not None}
        return (";".join(f"{k}={x}" for k, x in parts.items()) or None), parts
    return id_str(v), {}


def preferred_name(names, key="name"):
    """Primer nombre en español; si no, en inglés; si no, el primero no vacío."""
    valid = [n for n in names or [] if isinstance(n, dict) and to_str(n.get(key))]
    for lang in ("es", "en"):
        for n in valid:
            if n.get("lang") == lang:
                return n[key]
    return valid[0][key] if valid else None


def str_list(v):
    return [s for s in (to_str(x) for x in v or [] if not isinstance(x, (dict, list))) if s]


def inverted_index_json(v):
    """Índice invertido (palabra → posiciones) como JSON compacto. Un texto se convierte a índice."""
    if isinstance(v, str):
        idx = {}
        for i, word in enumerate(v.split()):
            idx.setdefault(word, []).append(i)
        v = idx
    if not isinstance(v, dict) or not v:
        return None
    clean = {str(k): [int(p) for p in pos if _number(p) is not None]
             for k, pos in v.items() if isinstance(pos, list)}
    return json.dumps(clean, ensure_ascii=False, separators=(",", ":")) if clean else None


def provenance(doc):
    """updated[] → (fuentes ordenadas, fecha de actualización más reciente)."""
    srcs, last = set(), None
    for u in doc.get("updated") or []:
        if not isinstance(u, dict):
            continue
        s = to_str(u.get("source"))
        if s:
            srcs.add(s)
        t = _number(u.get("time"))
        if t is not None and (last is None or t > last):
            last = t
    return sorted(srcs), to_datetime(last)


def citations_by_source(doc):
    """citations_count[] → {fuente: conteo}."""
    out = {}
    for c in doc.get("citations_count") or []:
        if isinstance(c, dict) and to_str(c.get("source")):
            out[c["source"]] = to_uint(c.get("count"), 2 ** 64 - 1)
    return out

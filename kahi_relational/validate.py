"""Validaciones 1–9 de docs/esquema_relacional.md sobre las tablas <tabla><suffix> de una carga.

Las tablas cargadas están en <database>_staging; las publicadas (validación 8), en <database>.

Cada validación termina en ok, aviso (informe; no impide publicar) o falla (impide publicar).
"""

from dataclasses import asdict, dataclass, field

from .loader import staging_db
from .schema import COLLECTIONS, TABLES, tables_for
from .transform.person import PERSON_ID_SOURCES

OK, WARN, FAIL, SKIP = "ok", "aviso", "falla", "omitida"
MAX_ERROR_RATE = 0.001  # validación 4: errores de transformación tolerados por colección
EXAMPLES = 5

# Validación 5: (tabla hija, columna, tabla principal, llave de la principal).
ORPHAN_CHECKS = [
    ("work_authors", "person_id", "person", "person_id"),
    ("work_author_affiliations", "affiliation_id", "affiliations", "affiliation_id"),
    ("works", "source_id", "sources", "source_id"),
    ("work_groups", "group_id", "affiliations", "affiliation_id"),
    ("work_subjects", "subject_id", "subjects", "subject_id"),
    ("work_topics", "topic_id", "topics", "topic_id"),
    ("person_affiliations", "affiliation_id", "affiliations", "affiliation_id"),
    ("affiliation_relations", "related_id", "affiliations", "affiliation_id"),
    ("project_authors", "person_id", "person", "person_id"),
    ("project_author_affiliations", "affiliation_id", "affiliations", "affiliation_id"),
    ("project_groups", "group_id", "affiliations", "affiliation_id"),
    ("patent_authors", "person_id", "person", "person_id"),
    ("patent_groups", "group_id", "affiliations", "affiliation_id"),
    ("event_authors", "person_id", "person", "person_id"),
    ("event_groups", "group_id", "affiliations", "affiliation_id"),
]

PLACEHOLDER_DOI = r"^10\.000\d/"  # validación 7: _id con forma de DOI de relleno

# Validación 9: documentos de identidad en cualquier tabla <entidad>_external_ids.
IDENTITY_SOURCES = ("Cédula de Ciudadanía", "Cédula de Extranjería", "Passport", "Pasaporte",
                    "Tarjeta de Identidad")
ID_WITH_NATIONAL_ID = r"^[0-9]+-[0-9]{5,}-[0-9]{10}$"  # fila-cédula-marca de tiempo (ciarp)


@dataclass
class Check:
    number: int
    name: str
    status: str
    detail: str
    data: dict = field(default_factory=dict)


MAIN_KEY = {"works": "work_id", "person": "person_id", "affiliations": "affiliation_id",
            "sources": "source_id", "subjects": "subject_id", "projects": "project_id",
            "patents": "patent_id", "events": "event_id"}


class Validator:
    def __init__(self, client, database, stats, suffix="_tmp", published_suffix=""):
        self.c, self.db, self.stats = client, database, stats
        self.staging = staging_db(database)
        self.suffix, self.published_suffix = suffix, published_suffix
        self.collections = list(stats["collections"])

    # --- utilidades ---
    def _where(self, table, suffix):
        """suffix None: tabla cargada (staging); si no, la publicada con ese sufijo."""
        if suffix is None:
            return self.staging, table + self.suffix
        return self.db, table + suffix

    def _t(self, table, suffix=None):
        db, name = self._where(table, suffix)
        return f"`{db}`.`{name}`"

    def _exists(self, table, suffix=None):
        db, name = self._where(table, suffix)
        return bool(self.c.command(
            f"SELECT count() FROM system.tables WHERE database = '{db}' AND name = '{name}'"))

    def _count(self, table, suffix=None):
        return int(self.c.command(f"SELECT count() FROM {self._t(table, suffix)}"))

    def _loaded(self, table):
        return any(t.name == table for c in self.collections + ["*"] for t in tables_for(c))

    # --- validaciones ---
    def rows_main(self):
        bad, detail = {}, []
        partial = bool(self.stats.get("sample") or self.stats.get("limit"))
        for coll, s in self.stats["collections"].items():
            n = self._count(coll)
            expected = s["docs"] if partial else s.get("mongo_count", s["docs"])
            detail.append(f"{coll} {n}/{expected}")
            if n != s["docs"] or n != expected:
                bad[coll] = {"clickhouse": n, "leidos": s["docs"], "mongo": s.get("mongo_count")}
        return Check(1, "filas de tablas principales = documentos en Mongo",
                     FAIL if bad else OK, ", ".join(detail), bad)

    def rows_loaded(self):
        bad = {}
        expected = self.stats.get("rows", {})
        for coll in self.collections + ["*"]:
            for t in tables_for(coll):
                n = self._count(t.name)
                if n != expected.get(t.name, 0):
                    bad[t.name] = {"clickhouse": n, "etl": expected.get(t.name, 0)}
        total = sum(expected.values())
        return Check(2, "filas en ClickHouse = filas emitidas por el ETL", FAIL if bad else OK,
                     f"{len(expected)} tablas, {total} filas" if not bad else f"{len(bad)} tablas "
                     "no coinciden", bad)

    def duplicate_ids(self):
        bad = {}
        for coll in self.collections:
            key = MAIN_KEY[coll]
            r = self.c.query(f"SELECT sum(n - 1), groupArray({EXAMPLES})(k) FROM "
                             f"(SELECT {key} AS k, count() AS n FROM {self._t(coll)} "
                             f"GROUP BY k HAVING n > 1)").result_rows[0]
            if r[0]:
                bad[coll] = {"duplicados": int(r[0]), "ejemplos": list(r[1])}
        return Check(3, "ids duplicados en tablas principales", FAIL if bad else OK,
                     "ninguno" if not bad else f"{sorted(bad)}", bad)

    def transform_errors(self):
        status, detail, data = OK, [], {}
        for coll, s in self.stats["collections"].items():
            if not s["errors"]:
                continue
            rate = s["errors"] / max(s["docs"], 1)
            data[coll] = {"errores": s["errors"], "tasa": round(rate, 6),
                          "ejemplos": s.get("error_samples", [])[:EXAMPLES]}
            detail.append(f"{coll} {s['errors']} ({rate:.4%})")
            status = FAIL if rate > MAX_ERROR_RATE else (WARN if status == OK else status)
        return Check(4, f"documentos con forma no prevista (falla si > {MAX_ERROR_RATE:.1%})",
                     status, ", ".join(detail) or "ninguno", data)

    def orphans(self):
        data, detail = {}, []
        for child, col, parent, key in ORPHAN_CHECKS:
            if not (self._loaded(child) and self._loaded(parent)):
                continue
            r = self.c.query(
                f"SELECT count(), groupArray({EXAMPLES})(x) FROM (SELECT DISTINCT {col} AS x "
                f"FROM {self._t(child)} WHERE notEmpty(ifNull({col}, '')) AND {col} NOT IN "
                f"(SELECT {key} FROM {self._t(parent)}))").result_rows[0]
            if r[0]:
                data[f"{child}.{col}"] = {"ids_distintos": int(r[0]), "ejemplos": list(r[1])}
                detail.append(f"{child}.{col} {r[0]}")
        return Check(5, "ids sin registro en su tabla principal (informe)", WARN if data else OK,
                     ", ".join(detail) or "ninguno", data)

    def id_whitelist(self):
        if not self._loaded("person_external_ids"):
            return Check(6, "lista blanca de ids de personas", SKIP, "person no se cargó")
        allowed = ", ".join(f"'{s}'" for s in sorted(PERSON_ID_SOURCES))
        leaked = self.c.query(f"SELECT source, count() FROM {self._t('person_external_ids')} "
                              f"WHERE source NOT IN ({allowed}) GROUP BY source").result_rows
        dropped = {k.split(":", 1)[1]: v for k, v in
                   self.stats.get("dropped", {}).get("person_external_ids", {}).items()
                   if k.startswith("fuente_no_permitida:")}
        if leaked:
            return Check(6, "lista blanca de ids de personas", FAIL,
                         f"fuentes no permitidas en la tabla: {dict(leaked)}", {"en_tabla": dict(leaked)})
        return Check(6, "lista blanca de ids de personas", OK,
                     f"descartadas por el ETL: {dropped or 'ninguna'}", {"descartadas": dropped})

    def placeholder_dois(self):
        if not self._loaded("works"):
            return Check(7, "_id con forma de DOI de relleno", SKIP, "works no se cargó")
        n, ex = self.c.query(f"SELECT count(), groupArray({EXAMPLES})(work_id) FROM "
                             f"{self._t('works')} WHERE match(work_id, '{PLACEHOLDER_DOI}')"
                             ).result_rows[0]
        return Check(7, "_id con forma de DOI de relleno (informe)", WARN if n else OK,
                     f"{n} obras, ej. {list(ex)}" if n else "ninguna",
                     {"obras": int(n), "ejemplos": list(ex)})

    def removed_ids(self):
        data, detail = {}, []
        for coll in self.collections:
            if not self._exists(coll, self.published_suffix):
                continue
            key = MAIN_KEY[coll]
            pub = self._t(coll, self.published_suffix)
            n, ex = self.c.query(f"SELECT count(), groupArray({EXAMPLES})({key}) FROM {pub} "
                                 f"WHERE {key} NOT IN (SELECT {key} FROM {self._t(coll)})"
                                 ).result_rows[0]
            total = self._count(coll, self.published_suffix)
            if n:
                data[coll] = {"desaparecen": int(n), "de": total, "pct": round(100 * n / total, 3),
                              "ejemplos": list(ex)}
                detail.append(f"{coll} {n}/{total} ({100 * n / total:.2f} %)")
        if not any(self._exists(c, self.published_suffix) for c in self.collections):
            return Check(8, "ids publicados que desaparecen (informe)", SKIP,
                         "no hay versión publicada")
        return Check(8, "ids publicados que desaparecen (informe)", WARN if data else OK,
                     ", ".join(detail) or "ninguno", data)

    def identity_documents(self):
        """Sin ejemplos de ids: el reporte no debe repetir el dato que se busca."""
        sources = ", ".join(f"'{x}'" for x in IDENTITY_SOURCES)
        data = {}
        for t in TABLES:
            if not t.name.endswith("_external_ids") or not self._loaded(t.name):
                continue
            n, found = self.c.query(
                f"SELECT count(), groupUniqArray({EXAMPLES})(source) FROM {self._t(t.name)} "
                f"WHERE source IN ({sources}) OR match(id, '{ID_WITH_NATIONAL_ID}')").result_rows[0]
            if n:
                data[t.name] = {"filas": int(n), "fuentes": sorted(found)}
        return Check(9, "documentos de identidad en ids externos", FAIL if data else OK,
                     ", ".join(f"{k} {v['filas']} ({', '.join(v['fuentes'])})"
                               for k, v in data.items()) or "ninguno", data)

    def run(self):
        checks = [self.rows_main(), self.rows_loaded(), self.duplicate_ids(),
                  self.transform_errors(), self.orphans(), self.id_whitelist(),
                  self.placeholder_dois(), self.removed_ids(), self.identity_documents()]
        partial = bool(self.stats.get("sample") or self.stats.get("limit")) or \
            set(self.collections) != set(COLLECTIONS)
        status = FAIL if any(c.status == FAIL for c in checks) else OK
        return {"status": status, "publishable": status == OK and not partial,
                "partial_run": partial, "database": self.db, "staging": self.staging,
                "suffix": self.suffix,
                "checks": [asdict(c) for c in checks]}


def format_report(report):
    lines = [f"[{c['status'].upper():7s}] {c['number']}. {c['name']}: {c['detail']}"
             for c in report["checks"]]
    lines.append(f"Resultado: {report['status']}"
                 + (" | carga parcial (muestra, límite o colecciones): no publicable"
                    if report["partial_run"] else "")
                 + (" | publicable" if report["publishable"] else ""))
    return "\n".join(lines)

"""Orquestación del ETL: Mongo (Kahi) → filas relacionales → ClickHouse (<tabla>_tmp).

Log con el formato de ProgressLogger de Kahi: START, avance cada 5 % (mínimo 1000 documentos) o
60 s, y DONE. Al final escribe stats.json con lo leído, insertado, descartado y los errores.
"""

import json
import logging
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from pymongo import MongoClient

from . import __version__
from .load_info import data_cutoff
from .loader import Loader
from .schema import COLLECTIONS, TABLES, tables_for
from .transform import MODULES, Emitter

log = logging.getLogger("kahi_relational")
MAX_ERROR_SAMPLES = 20


def _cursor(coll, projection, limit, sample, batch_docs):
    """Devuelve (cursor, documentos esperados, documentos en la colección)."""
    mongo_count = coll.estimated_document_count()
    if sample:
        pipeline = [{"$sample": {"size": sample}}, {"$project": projection}]
        cur = coll.aggregate(pipeline, allowDiskUse=True, batchSize=batch_docs)
        return cur, min(sample, mongo_count), mongo_count
    cur = coll.find({}, projection=projection, batch_size=batch_docs)
    if limit:
        return cur.limit(limit), min(mongo_count, limit), mongo_count
    return cur, mongo_count, mongo_count


class _Progress:
    def __init__(self, tag, total):
        self.tag, self.total = tag, total
        self.step = max(1000, total // 20) if total else 1000
        self.t0 = self.last_t = time.monotonic()
        self.next_n = self.step
        log.info("[%s] START total=%d", tag, total)

    def update(self, n, rows, errors):
        now = time.monotonic()
        if n >= self.next_n or now - self.last_t >= 60:
            pct = 100 * n / self.total if self.total else 0
            rate = n / max(now - self.t0, 1e-9)
            log.info("[%s] %d/%d (%.1f%%) docs/s=%.0f filas=%d errores=%d",
                     self.tag, n, self.total, pct, rate, rows, errors)
            self.last_t = now
            while self.next_n <= n:
                self.next_n += self.step

    def done(self, n, rows, errors):
        secs = time.monotonic() - self.t0
        log.info("[%s] DONE leidos=%d filas=%d errores=%d segundos=%.0f",
                 self.tag, n, rows, errors, secs)
        return secs


def run(mongo_uri, mongo_db, client, database, collections=None, suffix="_tmp", limit=None,
        sample=None, batch_docs=1000, batch_rows=100_000, stats_path=None):
    collections = collections or COLLECTIONS
    db = MongoClient(mongo_uri)[mongo_db]
    loader = Loader(client, database, suffix, batch_rows)
    tables = [t for c in collections for t in tables_for(c)] + tables_for("*")
    loader.create_tables(tables)

    em = Emitter()
    stats = {"started_at": datetime.now(timezone.utc).isoformat(), "mongo_db": mongo_db,
             "data_cutoff": data_cutoff(db), "code_version": __version__,
             "database": database, "suffix": suffix, "limit": limit, "sample": sample,
             "collections": {}}
    for coll in collections:
        mod = MODULES[coll]
        cursor, total, mongo_count = _cursor(db[coll], mod.PROJECTION, limit, sample,
                                             batch_docs)
        before = Counter(loader.inserted)
        prog = _Progress(f"kahi_relational:{coll}", total)
        n = errors = 0
        error_samples = []
        for doc in cursor:
            n += 1
            cp = em.checkpoint()
            try:
                mod.transform(doc, em)
            except Exception as ex:  # se registra y se sigue; la validación decide si bloquea
                em.rollback(cp)
                errors += 1
                if len(error_samples) < MAX_ERROR_SAMPLES:
                    error_samples.append({"_id": str(doc.get("_id")), "error": repr(ex)})
            if n % batch_docs == 0:
                loader.add(em.take_rows())
                prog.update(n, sum(loader.inserted.values()) - sum(before.values()), errors)
        loader.add(em.take_rows())
        loader.flush()
        rows = {t: loader.inserted[t] - before[t] for t in loader.inserted
                if loader.inserted[t] - before[t]}
        secs = prog.done(n, sum(rows.values()), errors)
        stats["collections"][coll] = {"docs": n, "mongo_count": mongo_count, "errors": errors,
                                      "error_samples": error_samples, "rows": rows,
                                      "seconds": round(secs, 1)}

    loader.add({"topics": list(em.topics.values())})
    loader.flush()
    stats["rows"] = dict(sorted(loader.inserted.items()))
    stats["dropped"] = _nested(em.dropped)
    stats["notes"] = _nested(em.notes)
    stats["finished_at"] = datetime.now(timezone.utc).isoformat()
    if stats_path:
        Path(stats_path).parent.mkdir(parents=True, exist_ok=True)
        Path(stats_path).write_text(json.dumps(stats, ensure_ascii=False, indent=2))
    return stats


def _nested(counter):
    out = {}
    for (table, reason), n in sorted(counter.items()):
        out.setdefault(table, {})[reason] = n
    return out


__all__ = ["run", "TABLES"]

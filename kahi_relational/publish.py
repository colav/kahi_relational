"""Publicación: <db>_staging.<tabla>_tmp pasa a <db>.<tabla>; la versión publicada anterior queda
en <db>_staging.<tabla>_prev. Los lectores (permiso solo sobre <db>) no ven ni la carga ni la anterior.

EXCHANGE TABLES es atómico por tabla, no entre tablas: durante el cambio (segundos) una consulta que
cruce tablas puede ver una mezcla de versiones.
"""

import logging

from .loader import staging_db

log = logging.getLogger("kahi_relational")


def _exists(client, database, name):
    return bool(client.command(
        f"SELECT count() FROM system.tables WHERE database = '{database}' AND name = '{name}'"))


def publish(client, database, tables, suffix="_tmp", prev_suffix="_prev"):
    """Cambia cada <t>_tmp de staging por <t>. Exige que existan todas antes de tocar nada."""
    staging = staging_db(database)
    missing = [t.name for t in tables if not _exists(client, staging, t.name + suffix)]
    if missing:
        raise RuntimeError(f"faltan tablas {staging}.*{suffix}: {missing}")
    client.command(f"CREATE DATABASE IF NOT EXISTS `{database}`")
    done = []
    for t in tables:
        tmp, prev = (f"`{staging}`.`{t.name}{s}`" for s in (suffix, prev_suffix))
        main = f"`{database}`.`{t.name}`"
        if _exists(client, database, t.name):
            client.command(f"DROP TABLE IF EXISTS {prev}")
            client.command(f"EXCHANGE TABLES {tmp} AND {main}")
            client.command(f"RENAME TABLE {tmp} TO {prev}")
        else:
            client.command(f"RENAME TABLE {tmp} TO {main}")
        done.append(t.name)
    log.info("publicadas %d tablas en %s (anteriores en %s)", len(done), database, staging)
    return done


def rollback(client, database, tables, prev_suffix="_prev"):
    """Intercambia <t> y <t>_prev: vuelve a la versión anterior (y repetirlo la deshace)."""
    staging = staging_db(database)
    done = []
    for t in tables:
        if _exists(client, staging, t.name + prev_suffix) and _exists(client, database, t.name):
            client.command(f"EXCHANGE TABLES `{staging}`.`{t.name}{prev_suffix}` AND "
                           f"`{database}`.`{t.name}`")
            done.append(t.name)
    log.info("intercambiadas %d tablas con %s.*%s", len(done), staging, prev_suffix)
    return done

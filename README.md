# kahi_relational

Transforma la base Kahi (MongoDB) en 75 tablas relacionales de ClickHouse. El esquema, las reglas y
las decisiones están en [docs/esquema_relacional.md](docs/esquema_relacional.md).

## Uso

```bash
python -m venv .venv && .venv/bin/pip install -e '.[test]'

# DDL de las tablas
.venv/bin/kahi-relational ddl --database kahi

# Carga de prueba: 20.000 documentos al azar por colección en kahi_staging.<tabla>_tmp, y validación
export CH_PASSWORD=...        # nunca como argumento
.venv/bin/kahi-relational load --mongo-db kahi_dev_112026 --sample 20000 --validate

# Carga completa, validación y publicación (kahi_staging.<tabla>_tmp → kahi.<tabla>;
# la anterior queda en kahi_staging.<tabla>_prev)
.venv/bin/kahi-relational load --mongo-db kahi
.venv/bin/kahi-relational validate --stats <runs>/<carga>/stats.json
.venv/bin/kahi-relational publish --stats <runs>/<carga>/stats.json
.venv/bin/kahi-relational rollback          # vuelve a la versión anterior
```

`publish` no publica cargas parciales (`--sample`, `--limit` o sin las 8 colecciones) ni cargas con
validaciones que fallan. Las validaciones están descritas en el documento del esquema.
Cada `publish` y `rollback` deja una fila en `kahi.load_info` (qué carga está publicada y la fecha
de corte de Kahi que refleja).

`--ch-port` es 18123 por defecto (el ClickHouse de Kahi, en desarrollo y en colav.co). En colav.co el
8123 es el ClickHouse de `observatorio`: no usarlo.

ClickHouse de desarrollo (solo localhost): `deploy/docker-compose.dev.yml`, con la contraseña en
`deploy/.env` (no se versiona).

## Pruebas

```bash
.venv/bin/pytest                      # unitarias, con documentos reales anonimizados
CH_TEST=1 .venv/bin/pytest            # además, carga de prueba contra el ClickHouse de desarrollo
```

Los documentos de prueba (`tests/fixtures/colav_kahi.json`) salen de la base `kahi` de colav.co con
`scripts/fetch_fixtures.js`; los de personas se anonimizan antes de guardarse.

## Producción (colav.co)

| Pieza | Valor |
|---|---|
| Carpeta | `~/kahi_relational/deploy` (copia de `deploy/` de este repo) |
| Contenedor | `kahi_relational_ch` (ClickHouse 25.8), proyecto compose `kahi_relational`; aparte del ClickHouse de `observatorio` |
| Puerto | `127.0.0.1:18123` (HTTP), solo desde el propio servidor; sin exposición pública todavía |
| Recursos | `mem_limit 6g`, `cpus 6`; ClickHouse se limita a 5 GB (`prod/server.xml`) |
| Datos | volumen Docker `kahi_relational_ch_data` |
| Contraseñas | `~/kahi_relational/deploy/.env` (`600`), generadas en el servidor |

| Usuario | Para qué | Límites |
|---|---|---|
| `default` | administración, solo con `docker exec` | — |
| `kahi_etl` | carga, validación y publicación; solo en las bases `kahi` y `kahi_staging` | 3 GB por consulta |
| `kahi_read` | solo lectura (`SELECT ON kahi.*`) | 1,5 GB, 30 s, 1 M filas por consulta y 1.000 consultas por hora; puede bajarlos, no subirlos |
| `kahi_quyca` | backend quyca-dev (visor de ImpactU); solo lectura de `kahi`, base por defecto `kahi` | 1,5 GB, 30 s, 2 hilos y 1 M filas por consulta; 8 consultas simultáneas. Uso contado por visitante si quyca envía su IP en `X-ClickHouse-Quota` (cuota `quyca`, sin topes aún) |

```bash
cd ~/kahi_relational/deploy
docker compose -p kahi_relational -f docker-compose.prod.yml --env-file .env up -d   # levantar
docker compose -p kahi_relational -f docker-compose.prod.yml --env-file .env logs --tail 50
docker exec -it kahi_relational_ch clickhouse-client --password "$(grep ADMIN .env | cut -d= -f2)"
```

Carga completa (código en `~/kahi_relational/app`, venv en `~/kahi_relational/.venv`), desacoplada
con `scripts/run_detached.py` (log, PID y `state.json` en la carpeta de la corrida):

```bash
cd ~/kahi_relational
RUN=~/kahi_relational/runs/load_$(date +%Y%m%d_%H%M)
.venv/bin/python app/scripts/run_detached.py start --dir "$RUN" --env-file deploy/.env \
  --env CH_PASSWORD=CH_ETL_PASSWORD -- \
  .venv/bin/kahi-relational load --mongo-db kahi --stats-dir "$RUN" --validate
ln -sfn "$RUN" runs/latest
.venv/bin/python app/scripts/run_detached.py status --dir runs/latest
```

Caché de Mongo en colav.co: se bajó de 10,7 a 8 GB en caliente (2026-12-06) para dejar memoria a
ClickHouse. Para que sobreviva a un reinicio de `mongod`, en `/etc/mongod.conf`:

```yaml
storage:
  wiredTiger:
    engineConfig:
      cacheSizeGB: 8
```

`kahi_read` solo ve la base `kahi`; la carga y la versión anterior están en `kahi_staging`. Puede
bajar sus límites (la consola `/play` pide 1.000 filas), no subirlos ni dejarlos en 0.

Consultar desde el computador propio, por túnel SSH (en local, el 18123 lo usa el ClickHouse de
desarrollo):

```bash
ssh -N -L 28123:127.0.0.1:18123 colav.co     # dejar abierto
# navegador: http://localhost:28123/play  (usuario kahi_read)
# DBeaver: ClickHouse, host localhost, puerto 28123, base kahi, usuario kahi_read
```


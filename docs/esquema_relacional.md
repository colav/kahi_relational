# Kahi en ClickHouse: esquema relacional

Estado: esquema cerrado (fase 1), 2026-12-06. Fuente analizada: MongoDB `kahi` de colav.co, 2026-12-04,
con muestras aleatorias de 800 documentos por colección. Los conteos de filas son estimaciones a partir
de esas muestras.

## Objetivo

Publicar la base `kahi` de colav.co como tablas relacionales en un ClickHouse propio (contenedor
aparte del de `observatorio`), con tres formas de acceso: endpoints fijos, SQL de solo lectura para
usuarios registrados y descargas Parquet por versión. Este documento define qué tablas y columnas se
generan, de qué campo de Mongo sale cada una y qué se deja fuera.

## Fuente

| Colección | Documentos | `_id` |
|---|---|---|
| works | 3.184.119 | texto: DOI (`10.1037/xge0000585`), OpenAlex (`W1949639690`) u otros |
| person | 1.713.144 | texto (`0001497861`) |
| affiliations | 58.588 | texto: ROR (`03bp5hc83`) o grupo Minciencias (`COL0013951`, 8.255 grupos) |
| sources | 361.603 | texto: ISSN (`1580-0261`) |
| subjects | 65.026 | ObjectId |
| projects | 651.168 | texto; cerca de 2 % ObjectId |
| patents | 7.756 | texto (`PIV-0001251139-126-2`) |
| events | 306.155 | ObjectId |

Fuera de alcance: colecciones operativas (`patch_727_audit`, `news_*`, `patents_applicants_patch`,
`geo`).

## Convenciones

| Tema | Regla |
|---|---|
| Base de datos | `kahi` |
| Nombres | Tabla principal con el nombre de la colección (`works`, `person`…); tablas hijas `<entidad>_<lista>` (`work_titles`, `person_degrees`) |
| Llaves | `<entidad>_id String`. Un ObjectId pasa a texto hexadecimal de 24 caracteres |
| Listas ordenadas | Columna `position UInt32` desde 1 (orden de autores) |
| Tipos | Texto `String`; categorías (`source`, `lang`, `type`, `scheme`) `LowCardinality(String)`; conteos `UInt32`/`UInt64`; puntajes `Float32`; coordenadas `Float64`; `year_*` `Nullable(Int16)`; `Nullable` solo donde el dato puede faltar |
| Fechas | Kahi guarda segundos Unix. `-1` = desconocida → `NULL`. Se convierten a `Date32` en UTC: así quedan en el día correcto tanto las guardadas a medianoche UTC como las guardadas a medianoche de Colombia. Fechas fuera de 1900–2299 → `NULL` (el año sigue en `year_*`) |
| Ids normalizados | DOI sin prefijo y en minúscula; ids de OpenAlex sin URL (`https://openalex.org/T10479` → `T10479`, `…/subfields/1800` → `1800`) |
| Motor | `MergeTree` con `ORDER BY` la llave del padre. Las tablas de relación que se consultan al revés (obras de una persona, de una institución, búsqueda por DOI) llevan una `PROJECTION` ordenada por la otra llave |
| Columnas comunes de tablas principales | `data_sources Array(LowCardinality(String))` (← `updated[].source`: fuentes que aportaron al registro) y `updated_at DateTime` (← mayor `updated[].time`) |
| `provenance` | Se omite en todas las listas; se conserva `source` |

## Reglas de transformación

| Forma en Mongo | Resultado | Ejemplo |
|---|---|---|
| Campo simple | Columna | `year_published` → `works.year_published` |
| Objeto con un valor por registro | Columnas con nombre propio | `bibliographic_info.volume` → `works.volume` |
| Lista de textos | `Array(String)` | `keywords` → `works.keywords` |
| Lista de objetos | Tabla hija | `titles[]` → `work_titles` |
| Lista dentro de lista | Tabla con llaves de ambos niveles | `authors[].affiliations[]` → `work_author_affiliations(work_id, position, …)` |
| Copia de otra colección | Solo el id (y el nombre tal como se reportó, cuando sirve de respaldo) | `source.publisher`, `source.names`… no se copian; queda `works.source_id = '1692-3324'` |
| Fila repetida dentro del mismo registro | Se descarta y se cuenta en `stats.json` | El mismo DOI aportado por dos fuentes queda una vez en `work_external_ids` (8.804 repetidos en una muestra de 20.000 obras) |

Ejemplo completo: la obra `W1949639690` da 22 filas en 10 tablas: 1 en `works`, 2 en `work_titles`,
2 en `work_types`, 4 en `work_external_ids`, 1 en `work_external_urls`, 4 en `work_authors`, 1 en
`work_author_affiliations`, 1 en `work_abstracts`, 3 en `work_topics` y 3 en `work_subjects`.

## Tablas

Las columnas `*_id` son `String`; `*_date` son `Nullable(Date32)`. Se indica el tipo solo cuando no
se deduce de esas reglas.

### works (16 tablas, unos 245–315 M de filas)

| Tabla | Columnas | Origen | Filas |
|---|---|---|---|
| `works` | `work_id, doi, year_published, date_published, source_id, source_name, volume, issue, start_page, end_page, pages, book_title, publication_place, publisher_name, dissemination_medium, is_open_access, oa_status, oa_status_source, oa_url, has_repository_fulltext, apc_list_value, apc_list_currency, apc_list_value_usd, apc_paid_value, apc_paid_currency, apc_paid_value_usd, author_count, references_count, citations_count_openalex, citations_count_scholar, primary_topic_id, primary_topic_score, is_thesis, keywords, data_sources, updated_at` | `_id`, `doi`, `year_published`, `date_published`, `source.id/name`, `bibliographic_info.*`, `open_access.*`, `apc.*`, `citations_count[]`, `primary_topic`, `thesis`, `keywords`, `updated` | 3,2 M |
| `work_titles` | `work_id, title, lang, source` | `titles[]` | 6,0 M |
| `work_abstracts` | `work_id, abstract_inverted_index, lang, source` | `abstracts[].abstract` como JSON compacto (índice invertido, igual que OpenAlex) | 3,8 M |
| `work_types` | `work_id, source, type, level, parent, code, class` | `types[]` | 16,6 M |
| `work_external_ids` | `work_id, source, id, id_parts Map(String,String)` | `external_ids[]` | 15,3 M |
| `work_external_urls` | `work_id, source, url, repository_url, repository_affiliation_id` | `external_urls[]` y su `source_ref` | 6,0 M |
| `work_authors` | `work_id, position, person_id, full_name, role` | `authors[]` (`role` ← `type`, p. ej. `advisor`) | 45–80 M |
| `work_author_affiliations` | `work_id, position, person_id, affiliation_id, affiliation_name` | `authors[].affiliations[]` | 50–90 M |
| `work_groups` | `work_id, group_id` | `groups[].id` | 1,3 M |
| `work_subjects` | `work_id, scheme, subject_id, name, level` | `subjects[].subjects[]` | 23 M |
| `work_topics` | `work_id, topic_id, score, is_primary` | `topics[]`, `primary_topic` | 7,6 M |
| `work_references` | `work_id, referenced_id, source` | `references[]` | 48 M |
| `work_citations_by_year` | `work_id, year, cited_by_count` | `citations_by_year[]` | 5,7 M |
| `work_rankings` | `work_id, source, rank, level, date` | `ranking[]` (p. ej. `ART-ART_A1`) | 5,1 M |
| `work_rights` | `work_id, source, rights` | `rights[]` | 4,5 M |
| `work_minciencias_measurements` | `work_id, product_id, owner_id, group_id, convocatoria_id, convocatoria, convocatoria_date, presentation_year, presentation_date, product_class, typology, category, measurement_type, type_code, reported_title` | `bibliographic_info.minciencias.measured_products[].measurements[]` y `.measurements[]` | 2,0 M |

Notas:
- `work_abstracts` no trae el texto del resumen sino su índice invertido (palabra → posiciones). Buscar
  una palabra: `has(JSONExtractKeys(abstract_inverted_index), 'ferrocemento')`. Lo mismo para
  `patent_abstracts`.
- `work_authors.full_name` es el nombre como aparece en la obra; puede diferir de `person.full_name`.
- `work_references.referenced_id` es un id de OpenAlex (`W…`), no un `work_id` de Kahi. Para cruzarlo
  con `works` se usa `work_external_ids` con `source = 'openalex'`.
- `work_authors` varía mucho entre muestras (promedio de 14,5 a 25,7 autores por obra) por las obras
  con miles de autores (máximo visto: 3.002).
- Un autor sin id en Kahi se conserva con `person_id = ''` (nombre y posición siguen siendo datos de
  la obra). En la muestra local de `kahi_dev_112026` fueron 7,7 % de los autores; ej.: obra
  `00c5a3b6125f92c419d5af43`, posiciones 2 y 3.

### person (7 tablas, unos 15 M de filas)

| Tabla | Columnas | Origen | Filas |
|---|---|---|---|
| `person` | `person_id, full_name, first_names, last_names, initials, aliases Array(String), sex LowCardinality(Nullable(String)), h_index, h5_index, products_count, citations_count_openalex, citations_count_scholar, primary_topic_id, primary_topic_score, data_sources, updated_at` | campos raíz; `first_names[]` y `last_names[]` unidos con espacio; `sex` solo si la persona tiene `scienti` o `minciencias` en `updated[].source`, si no `NULL` | 1,7 M |
| `person_affiliations` | `person_id, affiliation_id, affiliation_name, position, start_date, end_date, years Array(UInt16)` | `affiliations[]` | 3,1 M |
| `person_external_ids` | `person_id, source, id, id_parts` | `external_ids[]`, con lista blanca | 5,3 M |
| `person_degrees` | `person_id, degree, date, source` | `degrees[]` | 1,7 M |
| `person_rankings` | `person_id, source, rank, rank_code, rank_order, date` | `ranking[]` (p. ej. `Investigador Asociado (I)`) | 1,0 M |
| `person_topics` | `person_id, topic_id, score, is_primary` | `topics[]`, `primary_topic` | 1,9 M |
| `person_subjects` | `person_id, scheme, subject_id, name, level` | `subjects[].subjects[]` | 0,5 M |

### affiliations (10 tablas, unos 1,5 M de filas)

Incluye instituciones, grupos de investigación, facultades y departamentos; se distinguen por
`affiliation_types.type` (`education`, `group`, `faculty`, `department`…).

| Tabla | Columnas | Origen | Filas |
|---|---|---|---|
| `affiliations` | `affiliation_id, name, year_established, status, status_source, abbreviations Array(String), aliases Array(String), h_index, h5_index, products_count, citations_count_openalex, citations_count_scholar, data_sources, updated_at` | campos raíz; `name` = primer nombre en español, si no en inglés, si no el primero | 58,6 k |
| `affiliation_names` | `affiliation_id, name, lang, source` | `names[]` | 486 k |
| `affiliation_types` | `affiliation_id, source, type` | `types[]` | 105 k |
| `affiliation_addresses` | `affiliation_id, city, city_code, state, state_code, country, country_code, postcode, lat, lng` | `addresses[]` | 64 k |
| `affiliation_external_ids` | `affiliation_id, source, id` | `external_ids[]` (ror, grid, isni, wikidata, fundref, nit…) | 205 k |
| `affiliation_external_urls` | `affiliation_id, source, url` | `external_urls[]` | 205 k |
| `affiliation_relations` | `affiliation_id, related_id, related_name` | `relations[]`. Kahi no guarda el tipo de relación (padre, hijo) | 29 k |
| `affiliation_rankings` | `affiliation_id, source, rank, rank_order, date, from_date, to_date, status, accreditation_resolution` | `ranking[]` (categoría de grupo, acreditación) | 187 k |
| `affiliation_subjects` | `affiliation_id, scheme, subject_id, name, level` | `subjects[].subjects[]` | 190 k |
| `affiliation_descriptions` | `affiliation_id, source, field, text` | `description[].description.TXT_*` (estado del arte, objetivos, plan de trabajo, retos, visión, producción destacada) | 95 k |

### sources (9 tablas, unos 26 M de filas)

| Tabla | Columnas | Origen | Filas |
|---|---|---|---|
| `sources` | `source_id, name, publisher_id, publisher_name, publisher_country_code, oa_status, oa_status_source, is_open_access, is_diamond, open_access_start_year, apc_usd, apc_charges, apc_currency, publication_time_weeks, plagiarism_detection, copyright_author_retains, copyright_url, has_waiver, waiver_url, scimago_best_quartile, products_count, works_count, global_products_count, global_citations_count, citations_count_openalex, keywords, languages, review_processes, abbreviations, data_sources, updated_at` | campos raíz; `is_open_access` e `is_diamond` son verdaderos si alguna entrada de `open_access[]` lo indica | 362 k |
| `source_names` | `source_id, name, lang, source` | `names[]` | 687 k |
| `source_types` | `source_id, source, type` | `types[]` | 900 k |
| `source_external_ids` | `source_id, source, id` | `external_ids[]` (issn, eissn…) | 1,45 M |
| `source_external_urls` | `source_id, source, url` | `external_urls[]` | 400 k |
| `source_rankings` | `source_id, source, category_name, rank, rank_order, from_date, to_date, issn` | `ranking[]` (cuartiles Scimago por categoría y periodo) | 19 M |
| `source_topics` | `source_id, topic_id, score, works_count, kind` | `topics[]` (`kind='topic'`) y `all_topics[]` (`kind='all_topics'`) | 2,7 M |
| `source_subjects` | `source_id, scheme, subject_id, name, level` | `subjects[].subjects[]` | 670 k |
| `source_licenses` | `source_id, type, url, by, nc, nd, sa` | `licenses[]` | 72 k |

### subjects (2 tablas)

| Tabla | Columnas | Origen | Filas |
|---|---|---|---|
| `subjects` | `subject_id, name, lang, level, description, description_lang, external_urls Array(String)` | `_id`, `names[0]`, `level`, `descriptions[0]`, `external_urls[].url` | 65 k |
| `subject_external_ids` | `subject_id, source, id` | `external_ids[]` | 195 k |

### projects (10 tablas, unos 7,5 M de filas)

| Tabla | Columnas | Origen | Filas |
|---|---|---|---|
| `projects` | `project_id, abstract, date_init, date_end, year_init, year_end, author_count, primary_topic_id, primary_topic_score, data_sources, updated_at` | campos raíz | 651 k |
| `project_titles` | `project_id, title, lang, source` | `titles[]` | 651 k |
| `project_authors` | `project_id, position, person_id, full_name` | `authors[]` | 716 k |
| `project_author_affiliations` | `project_id, position, person_id, affiliation_id, affiliation_name` | `authors[].affiliations[]` | 10 k |
| `project_groups` | `project_id, group_id` | `groups[].id` | 326 k |
| `project_types` | `project_id, source, type, level, parent, code, class` | `types[]` | 1,5 M |
| `project_external_ids` | `project_id, source, id, id_parts` | `external_ids[]` | 1,2 M |
| `project_external_urls` | `project_id, source, url` | `external_urls[]` | 977 k |
| `project_rankings` | `project_id, source, rank, level, date` | `ranking[]` | 520 k |
| `project_topics` | `project_id, topic_id, score, is_primary` | `topics[]`, `primary_topic` | 912 k |

### patents (12 tablas, menos de 0,2 M de filas)

| Tabla | Columnas | Origen |
|---|---|---|
| `patents` | `patent_id, jurisdiction, date_filed, year_filed, date_published, year_published, author_count, primary_topic_id, primary_topic_score, data_sources, updated_at` | campos raíz |
| `patent_applicants` | `patent_id, position, applicant_id, name, source, types Array(String)` | `applicants[]` (`applicant_id` puede ser nulo) |
| `patent_titles`, `patent_abstracts`, `patent_authors`, `patent_author_affiliations`, `patent_groups`, `patent_types`, `patent_external_ids`, `patent_external_urls`, `patent_rankings`, `patent_topics` | mismas columnas que sus equivalentes de `projects` y `works` | listas homónimas |

### events (8 tablas, unos 4 M de filas)

| Tabla | Columnas | Origen | Filas |
|---|---|---|---|
| `events` | `event_id, abstract, author_count, data_sources, updated_at` | campos raíz | 306 k |
| `event_titles`, `event_authors`, `event_author_affiliations`, `event_groups`, `event_types`, `event_external_ids`, `event_rankings` | mismas columnas que sus equivalentes de `projects` | listas homónimas | 0,3–0,9 M cada una |

### topics (1 tabla)

| Tabla | Columnas | Origen | Filas |
|---|---|---|---|
| `topics` | `topic_id, name, subfield_id, subfield_name, field_id, field_name, domain_id, domain_name` | valores distintos de `topics`, `primary_topic` y `all_topics` de todas las colecciones | 4,5 k |

Total: 75 tablas. Extrapolado de una carga de muestra (20.000 documentos al azar por colección de
`kahi_dev_112026`, 2026-12-06): unos 282 M de filas y unos 12,5 GiB en disco, de ellos 3,4 GiB de
proyecciones; works aporta 250 M de filas y 10,7 GiB. Se confirmará en la primera carga completa.

## Casos especiales (datos reales)

| Caso | Antes (Mongo) | Después (ClickHouse) |
|---|---|---|
| Resumen guardado como índice invertido | `W1949639690`: `abstracts[0].abstract` es un objeto de Mongo con 26 palabras (resumen: "Resumen es: Para simular el comportamiento de paneles prefabricados de pared delgada de ferrocemento, …") | `work_abstracts('W1949639690','{"Resumen":[0],"es:":[1],"Para":[2],…,"de":[6,9,12,…],…}','es','openalex')`: el mismo índice, como texto JSON |
| `publisher` objeto o texto | `1580-0261`: `{"country_code":"SI","name":"University of Ljubljana Press…","id":""}`; `2799-7898`: `""` | `publisher_name='University of Ljubljana Press…', publisher_country_code='SI', publisher_id=NULL`; para `2799-7898` todo `NULL` |
| Id externo como objeto | obra `10.0000/00`: `{"source":"scienti","id":{"COD_RH":"0000038740","COD_PRODUCTO":"20"}}` | `work_external_ids('10.0000/00','scienti','COD_PRODUCTO=20;COD_RH=0000038740',{'COD_PRODUCTO':'20','COD_RH':'0000038740'})`: claves ordenadas en `id`, consultables con `id_parts['COD_RH']` |
| `status` texto u objeto | `COL0000407`: `[{"source":"minciencias","status":"activo"}]`; `02d439m40`: `["active"]` | `status='activo', status_source='minciencias'`; `status='active', status_source=NULL` |
| Fecha desconocida | persona `0001497861`, afiliación `00jb9vg53`: `start_date 1514851200, end_date -1` | `start_date='2018-01-02', end_date=NULL` |
| Tema con ObjectId | `subjects[].subjects[].id = ObjectId('6aed38de76ca5d23837a52f7')` en works | `work_subjects.subject_id='6aed38de76ca5d23837a52f7'`, cruza con `subjects` |
| Tema de otro vocabulario | en person, affiliations y sources el `id` viene vacío. `COL0000407`: `{"id":"","name":"Salud Pública","external_ids":[{"source":"OCDE","id":"3C05"}]}` (bloque OCDE) y `{"id":"","name":"Micronutrientes"}` (bloque scienti) | `affiliation_subjects('COL0000407','OCDE','3C05','Salud Pública',2)` y `('COL0000407','scienti','','Micronutrientes',0)`: el código sale de `external_ids`; sin código queda `''` y el nombre. Niveles en texto (`"gran_area"` en sources) quedan `NULL` |
| DOI y referencia | `10.1037/xge0000585`: `doi "https://doi.org/10.1037/xge0000585"`, referencia `"https://openalex.org/W1492375252"` | `doi='10.1037/xge0000585'`, `referenced_id='W1492375252'` |
| Grupo | `groups[].id = 'COL0013951'` | `work_groups.group_id='COL0013951'` → `affiliations` con tipo `group` ("Métodos e instrumentos para la investigación en ciencias del comportamiento.") |

## Campos excluidos

| Motivo | Campos |
|---|---|
| Datos personales | `person.birthdate`, `age`, `birthplace`, `marital_status`. Ej.: la persona `0001497861` tiene `age` con valor |
| Auditoría interna de Kahi | `bibliographic_info.scienti` (candidatos de reconciliación), `bibliographic_info.minciencias.{link, links, product_ids, owner_ids, schema_version, scraping_type_catalog, type_catalog_*, source_rows, target_entity}`, `person._id_old`, `projects.topic_text`, `provenance` en listas |
| Derivables | `cited_by_api_url`, `bibliographic_info.bibtex`, `sources.works_count_result`, `sources.topics_threshold` |
| Vacíos en la muestra | `works.citations`, `person.related_works`, `person.keywords`, `person.degrees[].institutions`, `affiliations.campuses`, `citation_count` (todas las colecciones), `subjects.relations`, `subjects.abbreviations`, `events.date_held`, `events.year_held`, `events.external_urls`, `sources.addresses`, `sources.relations` (1 de 800) |
| Copias de otra colección | En `authors[]`: `external_ids`, `first_names`, `last_names`, `sex`, `ranking`. En `authors[].affiliations[]`: todo salvo `id` y `name`. En `source`: todo salvo `id` y `name`. En `groups[]`: todo salvo `id` |

### Lista blanca de ids de personas

`person_external_ids` solo acepta: `orcid`, `openalex`, `observed_orcids`, `scienti`, `scholar`,
`linkedin`, `researchgate`, `scopus`. Cualquier otra fuente se descarta y se informa.

Motivo: la `kahi` de colav.co no trae documentos de identidad, pero la construcción local
`kahi_dev_112026` sí: la obra `6af8a58eef640013a70a4be5` (doi `10.3823/1272`) tiene en
`authors.external_ids` un id con fuente "Cédula de Ciudadanía". Una versión futura podría traerlos.

## Validaciones del ETL

Las tablas nuevas solo reemplazan a las publicadas si pasan todas las validaciones que bloquean
(`kahi-relational validate` escribe `validation.json` junto a `stats.json`).

| # | Validación | Si falla |
|---|---|---|
| 1 | Filas de cada tabla principal = documentos leídos = documentos en Mongo (p. ej. `works` = 3.184.119) | Bloquea |
| 2 | Filas de cada tabla en ClickHouse = filas que el ETL insertó según `stats.json` (detecta pérdidas en la carga). Los descartes por fila vacía o repetida se informan aparte en `stats.json` | Bloquea |
| 3 | Ids duplicados en tablas principales | Bloquea |
| 4 | Documentos que el transformador no pudo procesar (forma de dato no prevista); sus filas se deshacen | Se registra con el `_id` y el error; bloquea si supera 0,1 % de la colección |
| 5 | Huérfanos: `person_id`, `affiliation_id`, `source_id`, `group_id`, `subject_id` o `topic_id` que no existen en su tabla principal (15 relaciones) | Informe con ids distintos y 5 ejemplos |
| 6 | Fuente fuera de la lista blanca en `person_external_ids`: el ETL la descarta; si aun así aparece en la tabla | Informe de descartes; bloquea si aparece en la tabla |
| 7 | `_id` con forma de DOI de relleno (prefijo `10.000N/`), como `10.0000/00` y `10.0001/756` | Informe |
| 8 | Ids de la versión publicada que ya no están en la nueva (los `_id` de Kahi se mantienen entre versiones) | Informe con porcentaje y ejemplos por colección |
| 9 | Documentos de identidad en cualquier `<entidad>_external_ids`: fuentes de documento (cédula, pasaporte, tarjeta de identidad) o ids con forma `fila-cédula-marca de tiempo` (el id `ciarp` de las obras, retirado el 2026-12-07) | Bloquea; el reporte da filas y fuentes, nunca los ids |

## Publicación y reversión

Dos bases: `kahi` (publicada; la única que ve el usuario de lectura) y `kahi_staging` (la carga en
curso, `<tabla>_tmp`, y la versión anterior, `<tabla>_prev`).

| Comando | Qué hace |
|---|---|
| `kahi-relational publish --stats <stats.json>` | Valida; si nada bloquea y la carga es completa (sin `--sample`/`--limit` y con las 8 colecciones), cambia cada `kahi_staging.<tabla>_tmp` por `kahi.<tabla>` con `EXCHANGE TABLES`. La versión anterior queda en `kahi_staging.<tabla>_prev` |
| `kahi-relational rollback` | Intercambia `kahi.<tabla>` y `kahi_staging.<tabla>_prev` (vuelve a la versión anterior; repetirlo lo deshace) |

`EXCHANGE TABLES` es atómico por tabla, no entre las 75: durante el cambio (segundos) una consulta
que cruce tablas puede ver versiones mezcladas. Antes de tocar nada, `publish` verifica que existan
todas las `<tabla>_tmp`.

`kahi.load_info` registra una fila en cada `publish` y cada `rollback`; la vigente es la de
`recorded_at` más reciente. No es una de las 75 tablas ni se intercambia. Columnas principales:
`load_id` (carpeta de la carga), `mongo_db`, `data_cutoff` (última ejecución correcta registrada en
`<mongo_db>.log`: los datos son Kahi a esa fecha), fechas de carga y de publicación, documentos por
colección, filas por tabla, resultado y avisos de la validación, y versión del código.

```sql
SELECT load_id, data_cutoff, published_at FROM kahi.load_info ORDER BY recorded_at DESC LIMIT 1
-- kahi_20261207_060910 | 2026-11-20 17:02:43 | 2026-12-07 18:21:06
```

## Decisiones tomadas (2026-12-06)

| Tema | Decisión |
|---|---|
| Resúmenes | Se publican como índice invertido en JSON, igual que OpenAlex, que los distribuye así por restricciones legales de las editoriales |
| Tablas | Una por entidad (75), no tablas genéricas compartidas por works, projects, patents y events |
| `_id` de Kahi | Se mantienen entre versiones: sirven como llave estable para cruzar descargas de versiones distintas (la validación 8 lo vigila) |
| `person.sex` | Se publica por persona solo si viene de fuentes abiertas: la persona debe tener `scienti` (CvLAC) o `minciencias` en `updated[].source`. Si solo viene de archivos de personal de instituciones (`staff`), queda `NULL`. Ej.: `6aefd9055e00d0d45e84c204` (solo `staff`): `"Hombre"` → `NULL`. En una muestra de 20.000 personas, cerca de 99 % de las que tienen sexo vienen de CvLAC/Minciencias, 1 % solo de `staff` y ninguna solo de OpenAlex |
| Nombre preferido | En `affiliations.name` y `sources.name`: primer nombre en español, si no en inglés, si no el primero |

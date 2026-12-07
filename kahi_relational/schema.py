"""Especificación única de las tablas relacionales de Kahi en ClickHouse.

De aquí salen el DDL (ddl.py), el orden de columnas del cargador (loader.py) y las pruebas que
verifican que cada transformador emite exactamente estas columnas. Ver docs/esquema_relacional.md.
"""

from dataclasses import dataclass, field

# Tipos de ClickHouse usados en el esquema.
S = "String"
NS = "Nullable(String)"
LC = "LowCardinality(String)"
NLC = "LowCardinality(Nullable(String))"
DATE = "Nullable(Date32)"
DT = "Nullable(DateTime('UTC'))"
YEAR = "Nullable(Int16)"
SMALL = "Nullable(Int16)"
INT = "Nullable(Int32)"
U32 = "UInt32"
NU32 = "Nullable(UInt32)"
NU64 = "Nullable(UInt64)"
F32 = "Nullable(Float32)"
F64 = "Nullable(Float64)"
BOOL = "Bool"
NBOOL = "Nullable(Bool)"
ARR_S = "Array(String)"
ARR_LC = "Array(LowCardinality(String))"
ARR_U16 = "Array(UInt16)"
MAP = "Map(String, String)"


@dataclass(frozen=True)
class Table:
    name: str
    collection: str  # colección de Mongo de origen; "*" si se arma con datos de varias
    columns: tuple  # tuplas (nombre, tipo)
    order_by: tuple
    projections: tuple = field(default=())  # tuplas (nombre, columnas de ORDER BY)

    @property
    def column_names(self):
        return [c for c, _ in self.columns]


def _common():
    return (("data_sources", ARR_LC), ("updated_at", DT))


# --- Constructores de tablas hijas con la misma forma en varias entidades ---------------------

def _titles(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_titles", coll, ((k, S), ("title", S), ("lang", LC), ("source", LC)), (k,))


def _abstracts(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_abstracts", coll,
                 ((k, S), ("abstract_inverted_index", S), ("lang", LC), ("source", LC)), (k,))


def _types(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_types", coll,
                 ((k, S), ("source", LC), ("type", S), ("level", SMALL), ("parent", NS),
                  ("code", NS), ("class", NS)), (k,))


def _external_ids(e, coll, parts=True):
    k = f"{e}_id"
    cols = ((k, S), ("source", LC), ("id", S)) + ((("id_parts", MAP),) if parts else ())
    return Table(f"{e}_external_ids", coll, cols, (k,), (("p_by_id", ("source", "id")),))


def _external_urls(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_external_urls", coll, ((k, S), ("source", LC), ("url", S)), (k,))


def _authors(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_authors", coll,
                 ((k, S), ("position", U32), ("person_id", S), ("full_name", S), ("role", NLC)),
                 (k, "position"), (("p_by_person", ("person_id", k)),))


def _author_affiliations(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_author_affiliations", coll,
                 ((k, S), ("position", U32), ("person_id", S), ("affiliation_id", S),
                  ("affiliation_name", NS)),
                 (k, "position"), (("p_by_affiliation", ("affiliation_id", k)),))


def _groups(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_groups", coll, ((k, S), ("group_id", S)), (k,),
                 (("p_by_group", ("group_id", k)),))


def _rankings(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_rankings", coll,
                 ((k, S), ("source", LC), ("rank", NS), ("level", SMALL), ("date", DATE)), (k,))


def _topics(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_topics", coll,
                 ((k, S), ("topic_id", S), ("score", F32), ("is_primary", BOOL)), (k,),
                 (("p_by_topic", ("topic_id", k)),))


def _subjects(e, coll):
    k = f"{e}_id"
    return Table(f"{e}_subjects", coll,
                 ((k, S), ("scheme", LC), ("subject_id", S), ("name", NS), ("level", SMALL)), (k,))


# --- works --------------------------------------------------------------------------------------

WORKS = [
    Table("works", "works", (
        ("work_id", S), ("doi", NS), ("year_published", YEAR), ("date_published", DATE),
        ("source_id", NS), ("source_name", NS),
        ("volume", NS), ("issue", NS), ("start_page", NS), ("end_page", NS), ("pages", NS),
        ("book_title", NS), ("publication_place", NS), ("publisher_name", NS),
        ("dissemination_medium", NS),
        ("is_open_access", NBOOL), ("oa_status", NLC), ("oa_status_source", NLC), ("oa_url", NS),
        ("has_repository_fulltext", NBOOL),
        ("apc_list_value", F64), ("apc_list_currency", NLC), ("apc_list_value_usd", F64),
        ("apc_paid_value", F64), ("apc_paid_currency", NLC), ("apc_paid_value_usd", F64),
        ("author_count", U32), ("references_count", NU32),
        ("citations_count_openalex", NU32), ("citations_count_scholar", NU32),
        ("primary_topic_id", NS), ("primary_topic_score", F32), ("is_thesis", NBOOL),
        ("keywords", ARR_S),
    ) + _common(), ("work_id",), (("p_by_source", ("source_id", "work_id")),)),
    _titles("work", "works"),
    _abstracts("work", "works"),
    _types("work", "works"),
    _external_ids("work", "works"),
    Table("work_external_urls", "works", (
        ("work_id", S), ("source", LC), ("url", S), ("repository_url", NS),
        ("repository_affiliation_id", NS)), ("work_id",)),
    _authors("work", "works"),
    _author_affiliations("work", "works"),
    _groups("work", "works"),
    _subjects("work", "works"),
    _topics("work", "works"),
    Table("work_references", "works",
          (("work_id", S), ("referenced_id", S), ("source", LC)), ("work_id",),
          (("p_by_referenced", ("referenced_id", "work_id")),)),
    Table("work_citations_by_year", "works",
          (("work_id", S), ("year", "UInt16"), ("cited_by_count", U32)), ("work_id", "year")),
    _rankings("work", "works"),
    Table("work_rights", "works", (("work_id", S), ("source", LC), ("rights", S)), ("work_id",)),
    Table("work_minciencias_measurements", "works", (
        ("work_id", S), ("product_id", NS), ("owner_id", NS), ("group_id", NS),
        ("convocatoria_id", NS), ("convocatoria", NS), ("convocatoria_date", DATE),
        ("presentation_year", YEAR), ("presentation_date", DATE), ("product_class", NS),
        ("typology", NS), ("category", NS), ("measurement_type", NS), ("type_code", NS),
        ("reported_title", NS)), ("work_id",)),
]

# --- person -------------------------------------------------------------------------------------

PERSON = [
    Table("person", "person", (
        ("person_id", S), ("full_name", S), ("first_names", S), ("last_names", S),
        ("initials", NS), ("aliases", ARR_S), ("sex", NLC),
        ("h_index", NU32), ("h5_index", NU32), ("products_count", NU32),
        ("citations_count_openalex", NU64), ("citations_count_scholar", NU64),
        ("primary_topic_id", NS), ("primary_topic_score", F32),
    ) + _common(), ("person_id",)),
    Table("person_affiliations", "person", (
        ("person_id", S), ("affiliation_id", S), ("affiliation_name", NS), ("position", NS),
        ("start_date", DATE), ("end_date", DATE), ("years", ARR_U16)), ("person_id",),
        (("p_by_affiliation", ("affiliation_id", "person_id")),)),
    _external_ids("person", "person"),
    Table("person_degrees", "person",
          (("person_id", S), ("degree", S), ("date", DATE), ("source", LC)), ("person_id",)),
    Table("person_rankings", "person", (
        ("person_id", S), ("source", LC), ("rank", NS), ("rank_code", NS), ("rank_order", INT),
        ("date", DATE)), ("person_id",)),
    _topics("person", "person"),
    _subjects("person", "person"),
]

# --- affiliations -------------------------------------------------------------------------------

AFFILIATIONS = [
    Table("affiliations", "affiliations", (
        ("affiliation_id", S), ("name", NS), ("year_established", YEAR), ("status", NLC),
        ("status_source", NLC), ("abbreviations", ARR_S), ("aliases", ARR_S),
        ("h_index", NU32), ("h5_index", NU32), ("products_count", NU32),
        ("citations_count_openalex", NU64), ("citations_count_scholar", NU64),
    ) + _common(), ("affiliation_id",)),
    Table("affiliation_names", "affiliations",
          (("affiliation_id", S), ("name", S), ("lang", LC), ("source", LC)), ("affiliation_id",)),
    Table("affiliation_types", "affiliations",
          (("affiliation_id", S), ("source", LC), ("type", S)), ("affiliation_id",),
          (("p_by_type", ("type", "affiliation_id")),)),
    Table("affiliation_addresses", "affiliations", (
        ("affiliation_id", S), ("city", NS), ("city_code", NS), ("state", NS),
        ("state_code", NS), ("country", NS), ("country_code", NLC), ("postcode", NS),
        ("lat", F64), ("lng", F64)), ("affiliation_id",)),
    _external_ids("affiliation", "affiliations", parts=False),
    _external_urls("affiliation", "affiliations"),
    Table("affiliation_relations", "affiliations",
          (("affiliation_id", S), ("related_id", S), ("related_name", NS)), ("affiliation_id",),
          (("p_by_related", ("related_id", "affiliation_id")),)),
    Table("affiliation_rankings", "affiliations", (
        ("affiliation_id", S), ("source", LC), ("rank", NS), ("rank_order", INT),
        ("date", DATE), ("from_date", DATE), ("to_date", DATE), ("status", NBOOL),
        ("accreditation_resolution", NS)), ("affiliation_id",)),
    _subjects("affiliation", "affiliations"),
    Table("affiliation_descriptions", "affiliations",
          (("affiliation_id", S), ("source", LC), ("field", LC), ("text", S)),
          ("affiliation_id",)),
]

# --- sources ------------------------------------------------------------------------------------

SOURCES = [
    Table("sources", "sources", (
        ("source_id", S), ("name", NS), ("publisher_id", NS), ("publisher_name", NS),
        ("publisher_country_code", NLC), ("oa_status", NLC), ("oa_status_source", NLC),
        ("is_open_access", NBOOL), ("is_diamond", NBOOL), ("open_access_start_year", YEAR),
        ("apc_usd", F64), ("apc_charges", F64), ("apc_currency", NLC),
        ("publication_time_weeks", NU32), ("plagiarism_detection", NBOOL),
        ("copyright_author_retains", NBOOL), ("copyright_url", NS), ("has_waiver", NBOOL),
        ("waiver_url", NS), ("scimago_best_quartile", NLC), ("products_count", NU32),
        ("works_count", NU32), ("global_products_count", NU32), ("global_citations_count", NU64),
        ("citations_count_openalex", NU64), ("keywords", ARR_S), ("languages", ARR_S),
        ("review_processes", ARR_S), ("abbreviations", ARR_S),
    ) + _common(), ("source_id",)),
    Table("source_names", "sources",
          (("source_id", S), ("name", S), ("lang", LC), ("source", LC)), ("source_id",)),
    Table("source_types", "sources",
          (("source_id", S), ("source", LC), ("type", S)), ("source_id",)),
    _external_ids("source", "sources", parts=False),
    _external_urls("source", "sources"),
    Table("source_rankings", "sources", (
        ("source_id", S), ("source", LC), ("category_name", NS), ("rank", NS),
        ("rank_order", INT), ("from_date", DATE), ("to_date", DATE), ("issn", NS)),
        ("source_id",)),
    Table("source_topics", "sources", (
        ("source_id", S), ("topic_id", S), ("score", F32), ("works_count", NU32),
        ("kind", LC)), ("source_id",), (("p_by_topic", ("topic_id", "source_id")),)),
    _subjects("source", "sources"),
    Table("source_licenses", "sources", (
        ("source_id", S), ("type", NS), ("url", NS), ("by", NBOOL), ("nc", NBOOL),
        ("nd", NBOOL), ("sa", NBOOL)), ("source_id",)),
]

# --- subjects -----------------------------------------------------------------------------------

SUBJECTS = [
    Table("subjects", "subjects", (
        ("subject_id", S), ("name", NS), ("lang", NLC), ("level", SMALL), ("description", NS),
        ("description_lang", NLC), ("external_urls", ARR_S),
    ) + _common(), ("subject_id",)),
    _external_ids("subject", "subjects", parts=False),
]

# --- projects -----------------------------------------------------------------------------------

PROJECTS = [
    Table("projects", "projects", (
        ("project_id", S), ("abstract", NS), ("date_init", DATE), ("date_end", DATE),
        ("year_init", YEAR), ("year_end", YEAR), ("author_count", U32),
        ("primary_topic_id", NS), ("primary_topic_score", F32),
    ) + _common(), ("project_id",)),
    _titles("project", "projects"),
    _authors("project", "projects"),
    _author_affiliations("project", "projects"),
    _groups("project", "projects"),
    _types("project", "projects"),
    _external_ids("project", "projects"),
    _external_urls("project", "projects"),
    _rankings("project", "projects"),
    _topics("project", "projects"),
]

# --- patents ------------------------------------------------------------------------------------

PATENTS = [
    Table("patents", "patents", (
        ("patent_id", S), ("jurisdiction", NLC), ("date_filed", DATE), ("year_filed", YEAR),
        ("date_published", DATE), ("year_published", YEAR), ("author_count", U32),
        ("primary_topic_id", NS), ("primary_topic_score", F32),
    ) + _common(), ("patent_id",)),
    Table("patent_applicants", "patents", (
        ("patent_id", S), ("position", U32), ("applicant_id", NS), ("name", NS),
        ("source", LC), ("types", ARR_LC)), ("patent_id", "position")),
    _titles("patent", "patents"),
    _abstracts("patent", "patents"),
    _authors("patent", "patents"),
    _author_affiliations("patent", "patents"),
    _groups("patent", "patents"),
    _types("patent", "patents"),
    _external_ids("patent", "patents"),
    _external_urls("patent", "patents"),
    _rankings("patent", "patents"),
    _topics("patent", "patents"),
]

# --- events -------------------------------------------------------------------------------------

EVENTS = [
    Table("events", "events", (
        ("event_id", S), ("abstract", NS), ("author_count", U32),
    ) + _common(), ("event_id",)),
    _titles("event", "events"),
    _authors("event", "events"),
    _author_affiliations("event", "events"),
    _groups("event", "events"),
    _types("event", "events"),
    _external_ids("event", "events"),
    _rankings("event", "events"),
]

# --- topics (dimensión armada con los temas de todas las colecciones) ---------------------------

TOPICS = [
    Table("topics", "*", (
        ("topic_id", S), ("name", NS), ("subfield_id", NS), ("subfield_name", NS),
        ("field_id", NS), ("field_name", NS), ("domain_id", NS), ("domain_name", NS)),
        ("topic_id",)),
]

TABLES = WORKS + PERSON + AFFILIATIONS + SOURCES + SUBJECTS + PROJECTS + PATENTS + EVENTS + TOPICS
BY_NAME = {t.name: t for t in TABLES}
COLLECTIONS = ["works", "person", "affiliations", "sources", "subjects", "projects", "patents",
               "events"]


def tables_for(collection):
    return [t for t in TABLES if t.collection == collection]

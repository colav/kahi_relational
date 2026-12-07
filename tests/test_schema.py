from kahi_relational.ddl import all_ddl, create_table_sql
from kahi_relational.schema import BY_NAME, COLLECTIONS, TABLES, tables_for


def test_75_tables_with_unique_names():
    assert len(TABLES) == 75
    assert len(BY_NAME) == 75


def test_tables_per_collection():
    expected = {"works": 16, "person": 7, "affiliations": 10, "sources": 9, "subjects": 2,
                "projects": 10, "patents": 12, "events": 8, "*": 1}
    assert {c: len(tables_for(c)) for c in COLLECTIONS + ["*"]} == expected


def test_columns_and_keys_are_consistent():
    for t in TABLES:
        names = t.column_names
        assert len(names) == len(set(names)), t.name
        for key in t.order_by:
            assert key in names, (t.name, key)
        for _, cols in t.projections:
            for key in cols:
                assert key in names, (t.name, key)


def test_no_personal_data_columns():
    forbidden = {"birthdate", "age", "birthplace", "marital_status"}
    for t in TABLES:
        assert not forbidden & set(t.column_names), t.name


def test_ddl():
    ddl = all_ddl("kahi", "_tmp")
    assert ddl.count("CREATE TABLE") == 75
    sql = create_table_sql(BY_NAME["work_authors"], "kahi", "_tmp")
    assert "CREATE TABLE `kahi`.`work_authors_tmp`" in sql
    assert "PROJECTION p_by_person (SELECT * ORDER BY (`person_id`, `work_id`))" in sql
    # works tiene una proyección por source_id, que admite nulos
    assert "allow_nullable_key = 1" in create_table_sql(BY_NAME["works"], "kahi")
    assert "allow_nullable_key" not in sql

"""The database layer must be read-only, describe the schema and run SELECTs."""
import sqlite3

import pytest

from core.db import connect_readonly, get_schema, list_tables, run_query


def test_write_through_readonly_connection_fails(tiny_db):
    con = connect_readonly(tiny_db)
    with pytest.raises(sqlite3.OperationalError):
        con.execute("DELETE FROM sales")
    with pytest.raises(sqlite3.OperationalError):
        con.execute("CREATE TABLE hacked (a INT)")
    con.close()


def test_run_query_refuses_writes_even_without_safety_check(tiny_db):
    with pytest.raises(sqlite3.DatabaseError):
        run_query(tiny_db, "DELETE FROM sales")
    assert len(run_query(tiny_db, "SELECT * FROM sales")) == 4  # nothing was deleted


def test_list_tables(tiny_db):
    assert list_tables(tiny_db) == ["products", "sales", "stores"]


def test_schema_has_columns_and_samples(tiny_db):
    schema = get_schema(tiny_db, sample_rows=3)
    assert "Table: sales" in schema
    assert "revenue REAL" in schema
    assert "Sample rows:" in schema
    assert "Basmati Rice 5kg" in schema


def test_schema_without_samples(tiny_db):
    schema = get_schema(tiny_db, sample_rows=0)
    assert "Sample rows:" not in schema
    assert "Table: stores" in schema


def test_run_query_returns_dataframe(tiny_db):
    df = run_query(tiny_db, "SELECT SUM(revenue) AS total FROM sales WHERE sale_date LIKE '2025-03%'")
    assert list(df.columns) == ["total"]
    assert df.iloc[0, 0] == 5900


def test_run_query_caps_rows(tiny_db):
    df = run_query(tiny_db, "SELECT * FROM sales", max_rows=2)
    assert len(df) == 2


def test_run_query_times_out(tiny_db):
    slow = (
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c) "
        "SELECT COUNT(*) FROM c"
    )
    with pytest.raises(TimeoutError):
        run_query(tiny_db, slow, timeout_s=0.5)


def test_missing_database_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        connect_readonly(tmp_path / "nope.db")

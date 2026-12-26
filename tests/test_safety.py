"""The SQL safety check must allow single SELECTs and block everything else."""
import pytest

from core.safety import check_sql


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM sales WHERE store_id = 1",
        "DROP TABLE products",
        "UPDATE sales SET revenue = 0",
        "INSERT INTO stores VALUES (9, 'x', 'y', 'z')",
        "PRAGMA table_info(sales)",
        "ATTACH DATABASE 'other.db' AS other",
        "DETACH DATABASE other",
        "CREATE TABLE t (a INT)",
        "ALTER TABLE sales ADD COLUMN x INT",
        "REPLACE INTO stores VALUES (1, 'a', 'b', 'c')",
        "VACUUM",
        "SELECT * FROM sales; DROP TABLE sales",
        "SELECT 1; SELECT 2",
        "WITH x AS (SELECT 1) DELETE FROM sales",
        "SELECT load_extension('evil')",
        "this is not sql at all ((",
        "",
    ],
)
def test_unsafe_sql_is_blocked(sql):
    result = check_sql(sql)
    assert result.ok is False
    assert result.reason


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM sales",
        "select city, sum(revenue) from sales join stores using(store_id) group by city",
        "WITH m AS (SELECT strftime('%m', sale_date) AS month, revenue FROM sales) SELECT month, SUM(revenue) FROM m GROUP BY month",
        "SELECT city FROM stores UNION SELECT category FROM products",
        "SELECT * FROM sales;",
    ],
)
def test_select_is_allowed(sql):
    assert check_sql(sql).ok is True


def test_limit_added_when_missing():
    result = check_sql("SELECT * FROM sales")
    assert result.ok
    assert result.sql.rstrip().endswith("LIMIT 1000")


def test_existing_limit_kept():
    result = check_sql("SELECT * FROM sales LIMIT 5")
    assert result.ok
    assert "LIMIT 1000" not in result.sql
    assert result.sql.endswith("LIMIT 5")


def test_limit_after_trailing_comment_still_works():
    result = check_sql("SELECT * FROM sales -- all rows")
    assert result.ok
    assert result.sql.splitlines()[-1] == "LIMIT 1000"

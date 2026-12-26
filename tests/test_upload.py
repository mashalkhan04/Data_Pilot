"""Uploads: CSV/Excel become a clean SQLite table in a separate file."""
import io

import pandas as pd
import pytest

from core.db import get_schema, run_query
from core.upload import clean_columns, clean_name, load_file


def test_clean_names():
    assert clean_name("Unit Price (PKR)") == "unit_price_pkr"
    assert clean_name("  Sale-Date ") == "sale_date"
    assert clean_name("2025 Sales") == "column_2025_sales"
    assert clean_name("%%%") == "column"


def test_duplicate_columns_are_renamed():
    assert clean_columns(["Amount", "amount", "AMOUNT ", "Amount_2"]) == ["amount", "amount_2", "amount_3", "amount_2_2"]


def test_csv_upload(tmp_path):
    csv = b"Product Name,Unit Price (PKR),Qty\nTea,1650,2\nMilk,220,5\n"
    db = tmp_path / "up.db"
    table = load_file(csv, "My Sales.csv", db)
    assert table == "my_sales"
    df = run_query(db, "SELECT product_name, unit_price_pkr, qty FROM my_sales ORDER BY qty")
    assert df["product_name"].tolist() == ["Tea", "Milk"]
    assert "Table: my_sales (2 rows)" in get_schema(db)


def test_excel_upload(tmp_path):
    buf = io.BytesIO()
    pd.DataFrame({"City": ["Lahore", "Karachi"], "Revenue": [10, 20]}).to_excel(buf, index=False)
    db = tmp_path / "up.db"
    table = load_file(buf.getvalue(), "cities.xlsx", db)
    assert run_query(db, f"SELECT SUM(revenue) AS s FROM {table}").iloc[0, 0] == 30


def test_two_files_in_one_database(tmp_path):
    db = tmp_path / "up.db"
    load_file(b"a,b\n1,2\n", "first.csv", db)
    load_file(b"c\n3\n", "second.csv", db)
    assert "Table: first" in get_schema(db) and "Table: second" in get_schema(db)


def test_bad_file_type(tmp_path):
    with pytest.raises(ValueError):
        load_file(b"hello", "notes.txt", tmp_path / "x.db")


def test_empty_file(tmp_path):
    with pytest.raises(ValueError):
        load_file(b"a,b\n", "empty.csv", tmp_path / "x.db")

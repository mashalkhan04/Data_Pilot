"""Shared test fixtures: a tiny SQLite database built fresh for each test."""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def tiny_db(tmp_path: Path) -> str:
    """A small stores/products/sales database (writable file, opened read-only by the code)."""
    path = tmp_path / "tiny.db"
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE stores (store_id INTEGER PRIMARY KEY, store_name TEXT, city TEXT, opened_date TEXT);
        CREATE TABLE products (product_id INTEGER PRIMARY KEY, product_name TEXT, category TEXT, unit_price REAL);
        CREATE TABLE sales (sale_id INTEGER PRIMARY KEY, sale_date TEXT, store_id INTEGER,
                            product_id INTEGER, quantity INTEGER, unit_price REAL, revenue REAL);
        INSERT INTO stores VALUES (1,'Lahore Gulberg','Lahore','2018-03-15'),(2,'Karachi Clifton','Karachi','2017-11-20');
        INSERT INTO products VALUES (1,'Basmati Rice 5kg','Rice & Grains',2400),(2,'Milk 1L','Dairy',220);
        INSERT INTO sales VALUES (1,'2025-03-01',1,1,2,2400,4800),(2,'2025-03-02',2,2,5,220,1100),
                                 (3,'2025-04-01',2,1,1,2400,2400),(4,'2025-04-15',1,2,3,220,660);
        """
    )
    con.commit()
    con.close()
    return str(path)

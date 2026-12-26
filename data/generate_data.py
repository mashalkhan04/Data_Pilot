"""Build the synthetic Pakistani retail database: data/datapilot.db (seed 42).

Creates three tables (stores, products, sales) using only pandas/numpy and
also saves each table as a CSV in data/ for the upload demo.
Run:  python data/generate_data.py
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

DATA_DIR = Path(__file__).resolve().parent
DB_PATH = DATA_DIR / "datapilot.db"
SEED = 42

STORES = [
    # store_id, store_name, city, opened_date, relative traffic
    (1, "Lahore Gulberg", "Lahore", "2018-03-15", 1.35),
    (2, "Lahore DHA", "Lahore", "2019-07-01", 1.20),
    (3, "Karachi Clifton", "Karachi", "2017-11-20", 1.45),
    (4, "Karachi Saddar", "Karachi", "2018-09-10", 1.30),
    (5, "Islamabad F-7", "Islamabad", "2020-02-05", 0.90),
    (6, "Islamabad Blue Area", "Islamabad", "2021-05-18", 0.80),
    (7, "Peshawar University Road", "Peshawar", "2020-10-12", 0.70),
    (8, "Peshawar Saddar", "Peshawar", "2022-04-25", 0.60),
]

PRODUCTS = [
    # product_name, category, unit_price (PKR), popularity weight
    ("Basmati Rice 5kg", "Rice & Grains", 2400.0, 1.6),
    ("Sella Rice 5kg", "Rice & Grains", 2100.0, 1.1),
    ("Wheat Flour 10kg", "Rice & Grains", 1500.0, 1.8),
    ("Daal Chana 1kg", "Rice & Grains", 380.0, 0.9),
    ("Cooking Oil 5L", "Cooking Oil", 2650.0, 1.4),
    ("Banaspati Ghee 1kg", "Cooking Oil", 560.0, 1.2),
    ("Canola Oil 3L", "Cooking Oil", 1750.0, 0.7),
    ("Sunflower Oil 1L", "Cooking Oil", 590.0, 0.8),
    ("Tea 950g", "Tea & Beverages", 1650.0, 1.7),
    ("Green Tea 30 Bags", "Tea & Beverages", 320.0, 0.6),
    ("Instant Coffee 100g", "Tea & Beverages", 950.0, 0.4),
    ("Rooh Afza 800ml", "Tea & Beverages", 480.0, 0.9),
    ("Red Chilli Powder 200g", "Spices", 260.0, 1.0),
    ("Turmeric Powder 200g", "Spices", 210.0, 0.8),
    ("Garam Masala 100g", "Spices", 230.0, 0.7),
    ("Biryani Masala 50g", "Spices", 120.0, 1.1),
    ("Milk 1L", "Dairy", 220.0, 2.2),
    ("Yogurt 1kg", "Dairy", 260.0, 1.5),
    ("Butter 200g", "Dairy", 480.0, 0.6),
    ("Cheese Slices 200g", "Dairy", 650.0, 0.4),
    ("Potato Chips 100g", "Snacks", 100.0, 1.3),
    ("Nimko 200g", "Snacks", 180.0, 1.0),
    ("Biscuits Family Pack", "Snacks", 240.0, 1.2),
    ("Chocolate Bar 50g", "Snacks", 150.0, 0.9),
]

BASE_TX_PER_STORE_DAY = 7.5

# Local taste: multiplies a product's popularity in one city.
CITY_AFFINITY = {
    "Islamabad": {"Instant Coffee 100g": 3.5, "Green Tea 30 Bags": 3.0, "Cheese Slices 200g": 3.0, "Butter 200g": 1.8},
    "Karachi": {"Biryani Masala 50g": 1.8, "Rooh Afza 800ml": 1.5},
    "Lahore": {"Wheat Flour 10kg": 1.3, "Yogurt 1kg": 1.4},
    "Peshawar": {"Tea 950g": 1.6, "Banaspati Ghee 1kg": 1.5},
}
WINTER_TEA_BOOST = {1: 1.3, 2: 1.15, 11: 1.2, 12: 1.4}  # month -> extra demand for Tea & Beverages


def build_tables(seed: int = SEED) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return (stores, products, sales) DataFrames. Same seed -> same data."""
    rng = np.random.default_rng(seed)

    stores = pd.DataFrame(
        [s[:4] for s in STORES], columns=["store_id", "store_name", "city", "opened_date"]
    )
    products = pd.DataFrame(
        [(i + 1, p[0], p[1], p[2]) for i, p in enumerate(PRODUCTS)],
        columns=["product_id", "product_name", "category", "unit_price"],
    )

    traffic = np.array([s[4] for s in STORES])
    base_pop = np.array([p[3] for p in PRODUCTS])
    is_tea = np.array([p[1] == "Tea & Beverages" for p in PRODUCTS])
    prices = products["unit_price"].to_numpy()

    def popularity(city: str, month: int) -> np.ndarray:
        pop = base_pop.copy()
        for i, p in enumerate(PRODUCTS):
            pop[i] *= CITY_AFFINITY.get(city, {}).get(p[0], 1.0)
        pop[is_tea] *= WINTER_TEA_BOOST.get(month, 1.0)
        return pop / pop.sum()

    dates = pd.date_range("2025-01-01", "2025-12-31", freq="D")
    rows = []
    for day in dates:
        growth = 1.0 + (0.03 * (day.month - 7) if day.month >= 8 else 0.0)  # mild growth from August
        weekend = 1.15 if day.day_of_week >= 5 else 1.0
        lam = BASE_TX_PER_STORE_DAY * traffic * growth * weekend
        counts = rng.poisson(lam)
        for store_idx, n in enumerate(counts):
            if n == 0:
                continue
            pids = rng.choice(len(PRODUCTS), size=n, p=popularity(STORES[store_idx][2], day.month))
            qty = rng.integers(1, 6, size=n)
            for pid, q in zip(pids, qty):
                rows.append((day.strftime("%Y-%m-%d"), store_idx + 1, pid + 1, int(q), prices[pid]))

    sales = pd.DataFrame(rows, columns=["sale_date", "store_id", "product_id", "quantity", "unit_price"])
    sales["revenue"] = (sales["quantity"] * sales["unit_price"]).round(2)
    sales.insert(0, "sale_id", np.arange(1, len(sales) + 1))
    return stores, products, sales


def write_db(stores: pd.DataFrame, products: pd.DataFrame, sales: pd.DataFrame, db_path: Path = DB_PATH) -> None:
    """Write the three tables (with primary keys) to a fresh SQLite file."""
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    try:
        con.executescript(
            """
            CREATE TABLE stores (store_id INTEGER PRIMARY KEY, store_name TEXT, city TEXT, opened_date TEXT);
            CREATE TABLE products (product_id INTEGER PRIMARY KEY, product_name TEXT, category TEXT, unit_price REAL);
            CREATE TABLE sales (
                sale_id INTEGER PRIMARY KEY, sale_date TEXT, store_id INTEGER REFERENCES stores(store_id),
                product_id INTEGER REFERENCES products(product_id), quantity INTEGER, unit_price REAL, revenue REAL
            );
            """
        )
        stores.to_sql("stores", con, if_exists="append", index=False)
        products.to_sql("products", con, if_exists="append", index=False)
        sales.to_sql("sales", con, if_exists="append", index=False)
        con.commit()
    finally:
        con.close()


def main() -> None:
    stores, products, sales = build_tables()
    write_db(stores, products, sales)
    for name, df in [("stores", stores), ("products", products), ("sales", sales)]:
        df.to_csv(DATA_DIR / f"{name}.csv", index=False)
        print(f"{name:<9} {len(df):>6} rows")
    print(f"Database written to {DB_PATH}")


if __name__ == "__main__":
    main()

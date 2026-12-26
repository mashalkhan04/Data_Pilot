"""Turn an uploaded CSV/Excel file into a table in a separate SQLite file under uploads/.

This is the only place in DataPilot that writes to a database; the agent only reads.
"""
from __future__ import annotations

import io
import re
import sqlite3
from pathlib import Path

import pandas as pd

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}


def clean_name(name: str, fallback: str = "column") -> str:
    """Lowercase, spaces -> _, drop symbols, never start with a digit."""
    text = str(name).strip().lower()
    text = re.sub(r"[\s\-./]+", "_", text)
    text = re.sub(r"[^a-z0-9_]", "", text)
    text = re.sub(r"_+", "_", text).strip("_")
    if not text:
        text = fallback
    if text[0].isdigit():
        text = f"{fallback}_{text}"
    return text


def clean_columns(columns: list[str]) -> list[str]:
    """Clean every column name and de-duplicate (amount, amount_2, amount_3...)."""
    seen: dict[str, int] = {}
    result = []
    for col in columns:
        base = clean_name(col)
        if base in seen:
            seen[base] += 1
            name = f"{base}_{seen[base]}"
            while name in seen:
                seen[base] += 1
                name = f"{base}_{seen[base]}"
        else:
            name = base
        seen.setdefault(name, 1)
        result.append(name)
    return result


def read_file(file_bytes: bytes, filename: str) -> pd.DataFrame:
    """Read CSV or Excel bytes into a DataFrame."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported file type '{ext}'. Please upload a CSV or Excel file.")
    if ext == ".csv":
        try:
            return pd.read_csv(io.BytesIO(file_bytes))
        except UnicodeDecodeError:
            return pd.read_csv(io.BytesIO(file_bytes), encoding="latin-1")
    return pd.read_excel(io.BytesIO(file_bytes))  # first sheet


def load_file(file_bytes: bytes, filename: str, db_path: str | Path) -> str:
    """Write the file as a table into db_path (created if needed) and return the table name."""
    df = read_file(file_bytes, filename)
    if df.empty or len(df.columns) == 0:
        raise ValueError("The file has no data rows.")
    df.columns = clean_columns([str(c) for c in df.columns])
    table = clean_name(Path(filename).stem, fallback="table")

    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    try:
        df.to_sql(table, con, if_exists="replace", index=False)
        con.commit()
    finally:
        con.close()
    return table

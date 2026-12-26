"""Read-only database access: connect, describe the schema, run a query safely."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from urllib.parse import quote

import pandas as pd

from core.config import MAX_ROWS, QUERY_TIMEOUT_S

# Actions SQLite may perform while running a query from the agent.
# Everything else (writes, PRAGMA, ATTACH, ...) is denied - a third safety layer
# on top of the sqlglot check and the read-only connection.
_ALLOWED_ACTIONS = {
    getattr(sqlite3, name)
    for name in ("SQLITE_SELECT", "SQLITE_READ", "SQLITE_FUNCTION", "SQLITE_RECURSIVE")
    if hasattr(sqlite3, name)
}


def _ro_uri(db_path: str | Path) -> str:
    path = Path(db_path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"Database not found: {path}")
    return f"file:{quote(path.as_posix(), safe='/:')}?mode=ro"


def connect_readonly(db_path: str | Path) -> sqlite3.Connection:
    """Open SQLite in read-only mode: any write raises sqlite3.OperationalError."""
    return sqlite3.connect(_ro_uri(db_path), uri=True, check_same_thread=False)


def list_tables(db_path: str | Path) -> list[str]:
    """Names of the user tables in the database."""
    con = connect_readonly(db_path)
    try:
        rows = con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        con.close()


def get_schema(db_path: str | Path, sample_rows: int = 3) -> str:
    """Describe every table (columns, types, row count, sample rows) as text for the LLM prompt."""
    con = connect_readonly(db_path)
    parts: list[str] = []
    try:
        for table in list_tables(db_path):
            qt = '"' + table.replace('"', '""') + '"'
            cols = con.execute(f"PRAGMA table_info({qt})").fetchall()
            n_rows = con.execute(f"SELECT COUNT(*) FROM {qt}").fetchone()[0]
            col_text = ", ".join(f"{c[1]} {c[2] or 'TEXT'}" + (" PRIMARY KEY" if c[5] else "") for c in cols)
            block = [f"Table: {table} ({n_rows} rows)", f"Columns: {col_text}"]
            fks = con.execute(f"PRAGMA foreign_key_list({qt})").fetchall()
            for fk in fks:
                block.append(f"Foreign key: {table}.{fk[3]} -> {fk[2]}.{fk[4]}")
            if sample_rows > 0:
                cur = con.execute(f"SELECT * FROM {qt} LIMIT {int(sample_rows)}")
                names = [d[0] for d in cur.description]
                block.append("Sample rows:")
                block.append("  " + " | ".join(names))
                for row in cur.fetchall():
                    block.append("  " + " | ".join(str(v) for v in row))
            parts.append("\n".join(block))
    finally:
        con.close()
    return "\n\n".join(parts)


def run_query(
    db_path: str | Path, sql: str, timeout_s: float = QUERY_TIMEOUT_S, max_rows: int = MAX_ROWS
) -> pd.DataFrame:
    """Run one SELECT on a read-only connection; abort after timeout_s; return at most max_rows rows."""
    con = connect_readonly(db_path)
    deadline = time.monotonic() + timeout_s

    def _progress() -> int:
        return 1 if time.monotonic() > deadline else 0  # non-zero aborts the query

    def _authorizer(action: int, *_args: object) -> int:
        return sqlite3.SQLITE_OK if action in _ALLOWED_ACTIONS else sqlite3.SQLITE_DENY

    con.set_progress_handler(_progress, 10_000)
    con.set_authorizer(_authorizer)
    try:
        cur = con.execute(sql)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchmany(max_rows)
        return pd.DataFrame(rows, columns=columns)
    except sqlite3.OperationalError as e:
        if "interrupted" in str(e).lower():
            raise TimeoutError(f"Query took longer than {timeout_s} seconds and was stopped.") from e
        raise
    finally:
        con.close()

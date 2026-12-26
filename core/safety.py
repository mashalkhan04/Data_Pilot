"""SQL safety check: allow exactly one read-only SELECT, block everything else."""
from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from core.config import MAX_ROWS


@dataclass
class SafetyResult:
    ok: bool
    sql: str
    reason: str


def _types(*names: str) -> tuple[type, ...]:
    """Look up sqlglot expression classes by name (names differ a little between versions)."""
    return tuple(getattr(exp, n) for n in names if hasattr(exp, n))


# Top-level statements we accept: SELECT (with or without WITH) and set operations of SELECTs.
ALLOWED_ROOTS = _types("Select", "Union", "Intersect", "Except", "SetOperation", "Subquery")

# Nodes that must never appear anywhere in the query tree.
FORBIDDEN_NODES = _types(
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable", "Merge",
    "Command", "Pragma", "Attach", "Detach", "TruncateTable", "Transaction", "Commit",
    "Rollback", "Use", "Set", "LoadData", "Copy",
)

# Statement keywords rejected up front (sqlglot may not fully parse some of them).
BLOCKED_KEYWORDS = {"pragma", "attach", "detach", "vacuum", "reindex", "replace", "insert", "update",
                    "delete", "drop", "alter", "create", "begin", "commit", "rollback"}
# Functions that must never be called from a query.
BLOCKED_FUNCTIONS = {"load_extension", "writefile", "readfile", "edit"}


def check_sql(sql: str, max_rows: int = MAX_ROWS) -> SafetyResult:
    """Return ok=True with a LIMITed query only if `sql` is exactly one SELECT statement."""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        return SafetyResult(False, sql or "", "Empty query.")

    first_word = text.split(None, 1)[0].lower()
    if first_word in BLOCKED_KEYWORDS:
        return SafetyResult(False, text, f"{first_word.upper()} is not allowed: DataPilot is read-only.")

    try:
        statements = [s for s in sqlglot.parse(text, read="sqlite") if s is not None]
    except Exception as e:  # sqlglot.errors.ParseError and friends
        return SafetyResult(False, text, f"The SQL could not be parsed: {str(e).splitlines()[0]}")

    if len(statements) != 1:
        return SafetyResult(False, text, f"Exactly one statement is allowed, found {len(statements)}.")

    root = statements[0]
    if not isinstance(root, ALLOWED_ROOTS):
        return SafetyResult(False, text, f"Only SELECT queries are allowed, got {root.key.upper()}.")

    for node in root.walk():
        node = node[0] if isinstance(node, tuple) else node  # older sqlglot yields tuples
        if isinstance(node, FORBIDDEN_NODES):
            return SafetyResult(False, text, f"The query contains a forbidden {node.key.upper()} operation.")
        if isinstance(node, exp.Anonymous) and (node.name or "").lower() in BLOCKED_FUNCTIONS:
            return SafetyResult(False, text, f"The function {node.name} is not allowed.")

    if root.args.get("limit") is None:
        text = f"{text}\nLIMIT {max_rows}"
    return SafetyResult(True, text, "OK")

"""Pick a chart for a result table using simple, predictable rules."""
from __future__ import annotations

import re
from typing import Any, Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

DATE_NAME_HINTS = ("date", "month", "day", "week", "year", "quarter", "period", "time")
DATE_VALUE_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$|^\d{4}-?Q[1-4]$|^Q[1-4]$", re.IGNORECASE)
MAX_BAR_ROWS = 30


def _numeric_cols(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])]


def _is_date_like(df: pd.DataFrame, col: str) -> bool:
    name_hit = any(h in str(col).lower() for h in DATE_NAME_HINTS)
    values = df[col].dropna().astype(str)
    value_hit = len(values) > 0 and values.map(lambda v: bool(DATE_VALUE_RE.match(v))).all()
    return value_hit or (name_hit and len(values) > 0)


def _label(col: str) -> str:
    return str(col).replace("_", " ").title()


def pick_chart(df: Optional[pd.DataFrame]) -> dict[str, Any]:
    """Return {"type": "number"|"line"|"bar"|"table", "figure": plotly Figure or None}."""
    if df is None or df.empty or len(df.columns) == 0:
        return {"type": "table", "figure": None}

    numeric = _numeric_cols(df)

    # 1 row with exactly one numeric value -> big number card
    if len(df) == 1 and len(numeric) == 1:
        col = numeric[0]
        others = [c for c in df.columns if c != col]
        title = f"{_label(col)}" + (f" - {df.iloc[0][others[0]]}" if others else "")
        fig = go.Figure(go.Indicator(mode="number", value=float(df.iloc[0][col]), title={"text": title},
                                     number={"valueformat": ",.2f" if df[col].dtype.kind == "f" else ",d"}))
        fig.update_layout(height=220, margin=dict(l=20, r=20, t=60, b=20))
        return {"type": "number", "figure": fig}

    date_cols = [c for c in df.columns if _is_date_like(df, c)]
    value_cols = [c for c in numeric if c not in date_cols]

    # time column + number -> line chart (one line per category if there is one)
    if date_cols and value_cols:
        x, y = date_cols[0], value_cols[-1]
        text_cols = [c for c in df.columns if c not in date_cols and c not in numeric]
        data = df.sort_values(x)
        fig = px.line(data, x=x, y=y, color=text_cols[0] if text_cols else None, markers=True,
                      labels={x: _label(x), y: _label(y)})
        fig.update_xaxes(type="category")
        return {"type": "line", "figure": fig}

    # category + number (up to 30 rows) -> bar chart, biggest first
    text_cols = [c for c in df.columns if c not in numeric]
    if text_cols and value_cols and len(df) <= MAX_BAR_ROWS:
        x, y = text_cols[0], value_cols[-1]
        data = df.sort_values(y, ascending=False)
        fig = px.bar(data, x=x, y=y, labels={x: _label(x), y: _label(y)})
        return {"type": "bar", "figure": fig}

    return {"type": "table", "figure": None}

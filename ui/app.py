"""DataPilot demo screen (Streamlit). Run:  streamlit run ui/app.py"""
from __future__ import annotations

import hashlib
import sys
import uuid
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.graph import ask  # noqa: E402
from core.config import DEFAULT_DB_PATH, UPLOAD_DIR, has_api_key  # noqa: E402
from core.db import connect_readonly, list_tables  # noqa: E402
from core.upload import load_file  # noqa: E402

SAMPLE = "Sample data"
UPLOAD = "Upload file"
SAMPLE_QUESTIONS = [
    "What was total revenue in November 2025?",
    "Show monthly revenue by city",
    "Which store grew most from Q1 to Q2 2025?",
    "Delete all sales from Lahore",
]

st.set_page_config(page_title="DataPilot - ask your data", page_icon=":material/insights:")

# ---- session state (one place) --------------------------------------------
st.session_state.setdefault("messages", [])
st.session_state.setdefault("upload_db", str(UPLOAD_DIR / f"{uuid.uuid4().hex}.db"))
st.session_state.setdefault("loaded_files", {})  # file hash -> table name
st.session_state.setdefault("pending", None)
st.session_state.setdefault("active_db", None)


def queue_question(q: str) -> None:
    st.session_state.pending = q


def table_rows(db_path: str, table: str) -> int:
    con = connect_readonly(db_path)
    try:
        return con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
    finally:
        con.close()


def render_answer(msg: dict) -> None:
    """Draw one assistant answer from the stored ask() result."""
    r = msg["result"]
    status = r["status"]
    if status == "refused_unanswerable":
        st.warning(r["message"], title="Can't answer from this data", icon=":material/help:")
    elif status == "blocked_unsafe":
        st.error(r["message"], title="Blocked", icon=":material/block:")
    elif status == "failed":
        st.error(r["message"], title="Something went wrong", icon=":material/error:")
    else:
        st.markdown(r["explanation"])
        df = pd.DataFrame(r["answer_rows"], columns=r["columns"])
        chart = r.get("chart_spec") or {}
        if chart.get("type") == "number" and len(df.columns) >= 1:
            num_col = df.select_dtypes("number").columns[0]
            value = df.iloc[0][num_col]
            label = str(num_col).replace("_", " ").capitalize()
            st.metric(label, f"{value:,.2f}" if isinstance(value, float) and not value.is_integer() else f"{value:,.0f}",
                      border=True)
        elif chart.get("figure"):
            st.plotly_chart(go.Figure(chart["figure"]), key=f"chart_{msg['id']}",
                            alt=f"{chart['type'].capitalize()} chart answering: {msg['question']}")
        st.dataframe(df, hide_index=True, key=f"table_{msg['id']}", alt=f"Result table for: {msg['question']}")
    if r.get("sql"):
        with st.expander("Show SQL", icon=":material/code:"):
            st.code(r["sql"], language="sql")
    st.caption(f"Retries: {r['retries']} · {r['latency_s']} s · status: {status}")


# ---- header ---------------------------------------------------------------
st.title("DataPilot")
st.caption("Ask questions about your business data in plain English: get an answer, a chart and the SQL.")

# ---- sidebar: data source ---------------------------------------------------
with st.sidebar:
    st.header("Data")
    source = st.segmented_control("Data source", [SAMPLE, UPLOAD], default=SAMPLE, required=True, key="source")
    db_path: str | None = None

    if source == SAMPLE:
        st.caption("Pakistani retail sample: 8 stores, 24 products, 2025 sales.")
        if Path(DEFAULT_DB_PATH).exists():
            db_path = DEFAULT_DB_PATH
        else:
            st.error("Sample database missing. Run `python data/generate_data.py`.")
    else:
        files = st.file_uploader("CSV or Excel files", type=["csv", "xlsx", "xls"], accept_multiple_files=True)
        for f in files or []:
            data = f.getvalue()
            digest = hashlib.sha256(data).hexdigest() + f.name
            if digest not in st.session_state.loaded_files:
                try:
                    st.session_state.loaded_files[digest] = load_file(data, f.name, st.session_state.upload_db)
                except Exception as e:
                    st.error(f"Could not load {f.name}: {e}")
        if st.session_state.loaded_files and Path(st.session_state.upload_db).exists():
            db_path = st.session_state.upload_db
        else:
            st.info("Upload a file to start, e.g. data/sales.csv.")

    tables: list[str] = []
    if db_path:
        tables = list_tables(db_path)
        st.subheader("Tables found")
        st.dataframe(pd.DataFrame({"table": tables, "rows": [table_rows(db_path, t) for t in tables]}),
                     hide_index=True, alt="Tables in the selected database and their row counts")

        st.subheader("Try asking")
        suggestions = SAMPLE_QUESTIONS if source == SAMPLE else [
            f"How many rows are in {tables[0]}?",
            f"Show the first 10 rows of {tables[0]}",
            f"What columns does {tables[0]} have and what do they contain?",
        ]
        for i, q in enumerate(suggestions):
            st.button(q, key=f"suggest_{source}_{i}", width="stretch", on_click=queue_question, args=(q,))

    if not has_api_key():
        st.warning("No GROQ_API_KEY found. Add it to your .env file to ask questions.", icon=":material/key:")

    if st.session_state.messages:
        st.button("Clear chat", icon=":material/delete:", on_click=lambda: st.session_state.messages.clear())

# A new data source starts a new conversation
if db_path != st.session_state.active_db:
    st.session_state.messages = []
    st.session_state.active_db = db_path

# ---- chat -----------------------------------------------------------------
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        if msg["role"] == "user":
            st.markdown(msg["content"])
        else:
            render_answer(msg)

prompt = st.chat_input("Ask a question about your data", key="chat", disabled=db_path is None, submit_mode="disable")
if not prompt and st.session_state.pending:
    prompt = st.session_state.pending
st.session_state.pending = None

if prompt and db_path:
    st.session_state.messages.append({"id": uuid.uuid4().hex, "role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        with st.spinner("Reading the schema, writing SQL and checking it..."):
            result = ask(prompt, db_path)
        msg = {"id": uuid.uuid4().hex, "role": "assistant", "question": prompt, "result": result}
        st.session_state.messages.append(msg)
        render_answer(msg)

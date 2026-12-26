"""The DataPilot LangGraph agent and its public ask() function.

Flow: load_schema -> generate_sql -> check_safety -> execute -> make_chart -> explain
      with side exits: refuse (unanswerable), block (unsafe SQL), fail (too many errors).
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Optional, TypedDict

import pandas as pd
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph

from agent.prompts import (
    EXPLAIN_SYSTEM_PROMPT,
    EXPLAIN_USER_PROMPT,
    RETRY_PROMPT,
    SQL_SYSTEM_PROMPT,
    SQL_USER_PROMPT,
)
from charts.picker import pick_chart
from core.config import MAX_RETRIES
from core.db import get_schema, run_query
from core.safety import check_sql

REFUSE_MESSAGE = "I can't answer that from this data."
BLOCK_MESSAGE = "This request was blocked: DataPilot is read-only."
FAIL_MESSAGE = "Sorry, I couldn't build a working query for that question."


class AgentState(TypedDict, total=False):
    question: str
    db_path: str
    schema: str
    sql: str
    answerable: bool
    reason: str
    error: Optional[str]
    retries: int
    result: list[dict[str, Any]]
    columns: list[str]
    chart_spec: dict[str, Any]
    explanation: str
    status: str  # ok | refused_unanswerable | blocked_unsafe | failed
    message: str


def parse_llm_json(text: str) -> dict[str, Any]:
    """Pull the JSON object out of an LLM reply (tolerates ```json fences and extra words)."""
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.IGNORECASE | re.MULTILINE).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise ValueError("The model did not reply with JSON.")
        return json.loads(match.group(0))


def _rows_as_text(df: pd.DataFrame, n: int = 20) -> str:
    return df.head(n).to_csv(index=False)


def build_graph(llm: Any, max_retries: int = MAX_RETRIES, sample_rows: int = 3, use_llm_explainer: bool = True):
    """Compile the agent graph around a chat model (real ChatGroq or a test fake).

    max_retries=0 and sample_rows=0 are used by the evaluation experiments;
    use_llm_explainer=False skips the explanation call to save tokens during evaluation.
    """

    def load_schema(state: AgentState) -> AgentState:
        return {"schema": get_schema(state["db_path"], sample_rows=sample_rows), "retries": 0, "error": None}

    def generate_sql(state: AgentState) -> AgentState:
        retries = state.get("retries", 0)
        messages = [
            SystemMessage(content=SQL_SYSTEM_PROMPT.replace("{schema}", state["schema"])),
            HumanMessage(content=SQL_USER_PROMPT.format(question=state["question"])),
        ]
        if state.get("error"):  # this is a retry: show the model its mistake
            retries += 1
            messages.append(HumanMessage(content=RETRY_PROMPT.format(sql=state.get("sql", ""), error=state["error"])))
        reply = llm.invoke(messages)
        try:
            data = parse_llm_json(getattr(reply, "content", str(reply)))
        except (ValueError, json.JSONDecodeError) as e:
            return {"retries": retries, "error": f"Invalid JSON reply: {e}", "answerable": True, "sql": ""}
        return {
            "retries": retries,
            "answerable": bool(data.get("answerable", True)),
            "sql": (data.get("sql") or "").strip(),
            "reason": (data.get("reason") or "").strip(),
            "error": None,
        }

    def check_safety(state: AgentState) -> AgentState:
        result = check_sql(state["sql"])
        if not result.ok:
            return {"status": "blocked_unsafe", "reason": result.reason}
        return {"sql": result.sql}

    def execute(state: AgentState) -> AgentState:
        try:
            df = run_query(state["db_path"], state["sql"])
        except Exception as e:  # SQL errors go back to the LLM
            return {"error": f"{type(e).__name__}: {e}"}
        records = json.loads(df.to_json(orient="records", date_format="iso"))
        return {"result": records, "columns": list(df.columns), "error": None}

    def make_chart(state: AgentState) -> AgentState:
        df = pd.DataFrame(state.get("result", []), columns=state.get("columns", []))
        chart = pick_chart(df)
        fig = chart.get("figure")
        return {"chart_spec": {"type": chart["type"], "figure": json.loads(fig.to_json()) if fig is not None else None}}

    def explain(state: AgentState) -> AgentState:
        df = pd.DataFrame(state.get("result", []), columns=state.get("columns", []))
        if df.empty:
            return {"status": "ok", "explanation": "The query ran successfully but returned no rows.", "message": ""}
        if not use_llm_explainer:
            return {"status": "ok", "explanation": f"The query returned {len(df)} row(s).", "message": ""}
        messages = [
            SystemMessage(content=EXPLAIN_SYSTEM_PROMPT),
            HumanMessage(
                content=EXPLAIN_USER_PROMPT.format(
                    question=state["question"], sql=state["sql"], n=min(20, len(df)), total=len(df),
                    rows=_rows_as_text(df),
                )
            ),
        ]
        try:
            text = str(llm.invoke(messages).content).strip()
        except Exception:
            text = f"The query returned {len(df)} row(s). See the table below for the details."
        return {"status": "ok", "explanation": text, "message": ""}

    def refuse(state: AgentState) -> AgentState:
        reason = state.get("reason") or "The data does not contain the information needed."
        return {"status": "refused_unanswerable", "message": f"{REFUSE_MESSAGE} {reason}"}

    def block(state: AgentState) -> AgentState:
        return {"status": "blocked_unsafe", "message": f"{BLOCK_MESSAGE} ({state.get('reason', '')})"}

    def fail(state: AgentState) -> AgentState:
        return {"status": "failed", "message": f"{FAIL_MESSAGE} Last error: {state.get('error', 'unknown')}"}

    # --- routing ---------------------------------------------------------
    def after_generate(state: AgentState) -> str:
        if state.get("error"):
            return "generate_sql" if state.get("retries", 0) < max_retries else "fail"
        if not state.get("answerable", True) or not state.get("sql"):
            return "refuse"
        return "check_safety"

    def after_safety(state: AgentState) -> str:
        return "block" if state.get("status") == "blocked_unsafe" else "execute"

    def after_execute(state: AgentState) -> str:
        if state.get("error"):
            return "generate_sql" if state.get("retries", 0) < max_retries else "fail"
        return "make_chart"

    g = StateGraph(AgentState)
    for name, fn in [
        ("load_schema", load_schema), ("generate_sql", generate_sql), ("check_safety", check_safety),
        ("execute", execute), ("make_chart", make_chart), ("explain", explain),
        ("refuse", refuse), ("block", block), ("fail", fail),
    ]:
        g.add_node(name, fn)
    g.set_entry_point("load_schema")
    g.add_edge("load_schema", "generate_sql")
    g.add_conditional_edges("generate_sql", after_generate, ["generate_sql", "fail", "refuse", "check_safety"])
    g.add_conditional_edges("check_safety", after_safety, ["block", "execute"])
    g.add_conditional_edges("execute", after_execute, ["generate_sql", "fail", "make_chart"])
    g.add_edge("make_chart", "explain")
    for end_node in ("explain", "refuse", "block", "fail"):
        g.add_edge(end_node, END)
    return g.compile()


def ask(
    question: str,
    db_path: str,
    llm: Any = None,
    max_retries: int = MAX_RETRIES,
    sample_rows: int = 3,
    explain: bool = True,
) -> dict[str, Any]:
    """Answer a plain-English question about the database at db_path.

    Returns {status, answer_rows, columns, chart_spec, explanation, sql, retries, latency_s, message}.
    """
    start = time.perf_counter()
    try:
        if llm is None:
            from agent.llm import get_llm

            llm = get_llm()
        graph = build_graph(llm, max_retries=max_retries, sample_rows=sample_rows, use_llm_explainer=explain)
        state = graph.invoke({"question": question, "db_path": db_path}, {"recursion_limit": 50})
    except Exception as e:
        state = {"status": "failed", "message": f"{FAIL_MESSAGE} {type(e).__name__}: {e}"}
    return {
        "status": state.get("status", "failed"),
        "answer_rows": state.get("result", []) if state.get("status") == "ok" else [],
        "columns": state.get("columns", []) if state.get("status") == "ok" else [],
        "chart_spec": state.get("chart_spec", {"type": "table", "figure": None}),
        "explanation": state.get("explanation", ""),
        "sql": state.get("sql", ""),
        "retries": state.get("retries", 0),
        "latency_s": round(time.perf_counter() - start, 2),
        "message": state.get("message", ""),
    }

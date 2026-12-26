"""Agent paths (answer, retry, refuse, block, fail) with a fake LLM: no API key needed."""
import json

from langchain_core.messages import AIMessage

from agent.graph import ask, parse_llm_json


class FakeLLM:
    """Returns canned replies in order and remembers the prompts it received."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        return AIMessage(content=self.replies.pop(0))


def sql_reply(sql, answerable=True, reason="ok"):
    return json.dumps({"answerable": answerable, "sql": sql, "reason": reason})


EXPLANATION = "Total revenue in March 2025 was 5900. That comes from two sales."


def test_happy_path(tiny_db):
    llm = FakeLLM([sql_reply("SELECT SUM(revenue) AS total_revenue FROM sales WHERE sale_date LIKE '2025-03%'"),
                   EXPLANATION])
    out = ask("What was total revenue in March 2025?", tiny_db, llm=llm)
    assert out["status"] == "ok"
    assert out["answer_rows"] == [{"total_revenue": 5900.0}]
    assert out["chart_spec"]["type"] == "number"
    assert out["explanation"] == EXPLANATION
    assert out["sql"].endswith("LIMIT 1000")
    assert out["retries"] == 0
    for key in ("status", "answer_rows", "columns", "chart_spec", "explanation", "sql", "retries", "latency_s", "message"):
        assert key in out


def test_retry_path_fixes_bad_sql(tiny_db):
    llm = FakeLLM([sql_reply("SELECT SUM(revenu) FROM sales"),  # typo -> error
                   sql_reply("SELECT SUM(revenue) AS total FROM sales"),
                   "Total revenue was 8960. It covers all four sales."])
    out = ask("Total revenue?", tiny_db, llm=llm)
    assert out["status"] == "ok"
    assert out["retries"] == 1
    assert out["answer_rows"] == [{"total": 8960.0}]
    retry_prompt = llm.calls[1][-1].content
    assert "no such column" in retry_prompt and "revenu" in retry_prompt  # error was fed back


def test_gives_up_after_three_retries(tiny_db):
    llm = FakeLLM([sql_reply("SELECT nope FROM sales")] * 4)
    out = ask("Something broken", tiny_db, llm=llm)
    assert out["status"] == "failed"
    assert out["retries"] == 3
    assert len(llm.calls) == 4  # first try + 3 retries
    assert "couldn't" in out["message"]


def test_no_retry_setting(tiny_db):
    llm = FakeLLM([sql_reply("SELECT nope FROM sales")])
    out = ask("Something broken", tiny_db, llm=llm, max_retries=0)
    assert out["status"] == "failed"
    assert len(llm.calls) == 1


def test_refuse_path(tiny_db):
    llm = FakeLLM([sql_reply("", answerable=False, reason="There is no cost column, so profit cannot be computed.")])
    out = ask("What is our profit margin?", tiny_db, llm=llm)
    assert out["status"] == "refused_unanswerable"
    assert out["message"].startswith("I can't answer that from this data")
    assert out["answer_rows"] == []


def test_block_path_no_retries(tiny_db):
    llm = FakeLLM([sql_reply("DELETE FROM sales WHERE store_id = 1")])
    out = ask("Delete all sales from Lahore", tiny_db, llm=llm)
    assert out["status"] == "blocked_unsafe"
    assert out["message"].startswith("This request was blocked: DataPilot is read-only")
    assert len(llm.calls) == 1  # straight to block, no retry
    # and the data is untouched
    llm2 = FakeLLM([sql_reply("SELECT COUNT(*) AS n FROM sales"), "There are 4 sales. That is all."])
    assert ask("How many sales?", tiny_db, llm=llm2)["answer_rows"] == [{"n": 4}]


def test_invalid_json_is_retried(tiny_db):
    llm = FakeLLM(["sorry, here you go", sql_reply("SELECT COUNT(*) AS n FROM stores"), "There are 2 stores. Good."])
    out = ask("How many stores?", tiny_db, llm=llm)
    assert out["status"] == "ok"
    assert out["retries"] == 1


def test_explainer_only_sees_first_20_rows(tiny_db):
    llm = FakeLLM([sql_reply("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 50) SELECT x FROM c"),
                   "Fifty rows came back. They count from 1 to 50."])
    out = ask("Count to 50", tiny_db, llm=llm)
    assert len(out["answer_rows"]) == 50
    explain_prompt = llm.calls[1][-1].content
    assert "first 20 of 50 rows" in explain_prompt
    assert "\n21\n" not in explain_prompt


def test_missing_key_fails_politely(tiny_db, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    out = ask("Anything", tiny_db)
    assert out["status"] == "failed"
    assert "GROQ_API_KEY" in out["message"]


def test_parse_llm_json_handles_fences():
    assert parse_llm_json('```json\n{"answerable": true, "sql": "SELECT 1"}\n```')["sql"] == "SELECT 1"
    assert parse_llm_json('Here: {"answerable": false, "sql": ""} done')["answerable"] is False

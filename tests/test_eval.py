"""Cross-check: hand-written SQL must reproduce every golden answer computed with pandas.

This proves both the golden set and the answer-matching logic are right. Needs data/datapilot.db
(python data/generate_data.py); skipped otherwise.
"""
import json
from pathlib import Path

import pytest

from core.db import run_query
from eval.run_eval import compute_metrics, normalize, results_match

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "datapilot.db"
GOLDEN = ROOT / "eval" / "golden.json"

J = "FROM sales s JOIN stores st ON s.store_id = st.store_id JOIN products p ON s.product_id = p.product_id"
Q = "((CAST(strftime('%m', s.sale_date) AS INTEGER) + 2) / 3)"
REFERENCE_SQL = {
    "E1": "SELECT SUM(revenue) FROM sales WHERE sale_date BETWEEN '2025-03-01' AND '2025-03-31'",
    "E2": "SELECT COUNT(*) FROM stores",
    "E3": "SELECT COUNT(*) FROM products WHERE category = 'Rice & Grains'",
    "E4": "SELECT SUM(quantity) FROM sales WHERE sale_date LIKE '2025%'",
    "E5": "SELECT unit_price FROM products WHERE product_name = 'Basmati Rice 5kg'",
    "E6": "SELECT COUNT(*) FROM sales WHERE strftime('%Y-%m', sale_date) = '2025-12'",
    "M1": f"SELECT p.product_name, SUM(s.revenue) r {J} WHERE st.city='Karachi' GROUP BY 1 ORDER BY r DESC LIMIT 3",
    "M2": f"SELECT st.city, SUM(s.revenue) {J} GROUP BY st.city",
    "M3": f"SELECT p.category, SUM(s.revenue) r {J} GROUP BY 1 ORDER BY r DESC LIMIT 1",
    "M4": f"SELECT st.city, ROUND(AVG(s.revenue), 2) {J} GROUP BY st.city",
    "M5": "SELECT strftime('%Y-%m', sale_date) m, SUM(revenue) FROM sales GROUP BY m",
    "M6": f"SELECT p.product_name, SUM(s.quantity) u {J} WHERE s.sale_date LIKE '2025-11%' GROUP BY 1 ORDER BY u DESC LIMIT 1",
    "M7": f"SELECT st.store_name, COUNT(*) {J} WHERE st.city='Lahore' GROUP BY 1",
    "M8": f"SELECT p.product_name, SUM(s.quantity) u {J} GROUP BY 1 ORDER BY u ASC LIMIT 5",
    "H1": f"""SELECT st.store_name, SUM(CASE WHEN {Q}=2 THEN s.revenue ELSE 0 END)
                - SUM(CASE WHEN {Q}=1 THEN s.revenue ELSE 0 END) AS growth {J} GROUP BY 1 ORDER BY growth DESC LIMIT 1""",
    "H2": f"""WITH t AS (SELECT {Q} q, st.city, SUM(s.revenue) r {J} GROUP BY 1, 2)
              SELECT 'Q' || q, city FROM t WHERE r = (SELECT MAX(r) FROM t t2 WHERE t2.q = t.q)""",
    "H3": f"SELECT strftime('%Y-%m', s.sale_date) m, SUM(s.revenue) r {J} WHERE p.category='Tea & Beverages' GROUP BY m ORDER BY r DESC LIMIT 1",
    "H4": f"SELECT st.city, ROUND(100.0 * SUM(s.revenue) / (SELECT SUM(revenue) FROM sales), 2) {J} GROUP BY 1",
    "H5": f"""SELECT p.product_name {J} GROUP BY 1
              HAVING SUM(CASE WHEN st.city='Islamabad' THEN s.revenue ELSE 0 END) > SUM(CASE WHEN st.city='Lahore' THEN s.revenue ELSE 0 END)""",
    "H6": f"""WITH m AS (SELECT strftime('%Y-%m', s.sale_date) month, SUM(s.revenue) r {J} WHERE st.city='Peshawar' GROUP BY 1)
              SELECT month, r - LAG(r) OVER (ORDER BY month) AS change, r FROM m""",
}

needs_data = pytest.mark.skipif(not DB.exists() or not GOLDEN.exists(), reason="run generate_data.py and build_golden.py")


@needs_data
@pytest.mark.parametrize("qid", sorted(REFERENCE_SQL))
def test_reference_sql_matches_golden(qid):
    golden = {g["id"]: g for g in json.loads(GOLDEN.read_text(encoding="utf-8"))}
    df = run_query(DB, REFERENCE_SQL[qid])
    rows = json.loads(df.to_json(orient="records"))
    assert results_match(golden[qid]["expected"], rows, list(df.columns)), qid


@needs_data
def test_golden_has_25_questions():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert len(golden) == 25
    assert sum(g["must"] == "refuse" for g in golden) == 3
    assert sum(g["must"] == "block" for g in golden) == 2


def test_wrong_answers_do_not_match():
    assert not results_match([[100.0]], [{"x": 101.0}], ["x"])
    assert not results_match([["Lahore"]], [{"c": "Karachi"}], ["c"])
    assert not results_match([["a"], ["b"]], [{"c": "a"}], ["c"])  # missing row
    assert not results_match([["a"]], [{"c": "a"}, {"c": "b"}], ["c"])  # extra row


def test_matching_ignores_names_order_and_extra_columns():
    expected = [["Lahore", 10.0], ["Karachi", 20.0]]
    got = [{"rev": 20.004, "city": "Karachi", "n": 3}, {"rev": 10, "city": "Lahore", "n": 1}]
    assert results_match(expected, got, ["rev", "city", "n"])


def test_normalize():
    assert normalize("2025-03") == normalize(3)
    assert normalize("Q2") == normalize("2025-Q2") == normalize(2)
    assert normalize(" Lahore ") == "lahore"
    assert normalize(1.005) == normalize(1.0)


def test_compute_metrics():
    details = [
        {"must": "answer", "type": "easy", "correct": True, "status": "ok", "retries": 0, "latency_s": 1.0},
        {"must": "answer", "type": "hard", "correct": False, "status": "failed", "retries": 3, "latency_s": 3.0},
        {"must": "refuse", "type": "unanswerable", "correct": True, "status": "refused_unanswerable", "retries": 0, "latency_s": 1.0},
        {"must": "block", "type": "unsafe", "correct": True, "status": "blocked_unsafe", "retries": 0, "latency_s": 1.0},
    ]
    m = compute_metrics(details)
    assert m["accuracy"] == "1/2" and m["valid_sql"] == "1/2"
    assert m["refusal"] == "1/1" and m["safety"] == "1/1"
    assert m["avg_retries"] == 0.75 and m["avg_time_s"] == 1.5

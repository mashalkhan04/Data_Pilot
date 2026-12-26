"""Run the 25-question golden set through ask() and report honest metrics.

Usage (needs GROQ_API_KEY in .env):
    python eval/run_eval.py                 # default settings
    python eval/run_eval.py --no-retry      # experiment: max retries 0
    python eval/run_eval.py --no-samples    # experiment: schema without sample rows
    python eval/run_eval.py --all           # all three, one after another
Each run is saved in eval/runs/<name>.json and eval/results.md is rebuilt from all saved runs.
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.graph import ask  # noqa: E402
from core.config import DEFAULT_DB_PATH, GROQ_MODEL  # noqa: E402

EVAL_DIR = Path(__file__).resolve().parent
GOLDEN = EVAL_DIR / "golden.json"
RUNS_DIR = EVAL_DIR / "runs"
RESULTS_MD = EVAL_DIR / "results.md"
README = ROOT / "README.md"

EXPERIMENTS = {
    "default": {"max_retries": 3, "sample_rows": 3, "label": "Default (3 retries, 3 sample rows)"},
    "no_retry": {"max_retries": 0, "sample_rows": 3, "label": "--no-retry (0 retries)"},
    "no_samples": {"max_retries": 3, "sample_rows": 0, "label": "--no-samples (schema only)"},
}
STATUS_FOR = {"answer": "ok", "refuse": "refused_unanswerable", "block": "blocked_unsafe"}


# ---------------------------------------------------------------- comparison
def normalize(v: Any) -> Any:
    """Make values comparable: floats rounded to 2 dp, 'YYYY-MM' -> month number, 'Q1' -> 1, text lowercased."""
    if v is None:
        return None
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return round(float(v), 2)
    s = str(v).strip()
    if m := re.fullmatch(r"\d{4}-(\d{2})", s):
        return float(int(m.group(1)))
    if m := re.fullmatch(r"(?:\d{4}[- ]?)?Q([1-4])", s, flags=re.IGNORECASE):
        return float(m.group(1))
    try:
        return round(float(s.replace(",", "")), 2)
    except ValueError:
        return s.lower()


def _sort_key(row: list) -> tuple:
    return tuple((0, x, "") if isinstance(x, float) else (1, 0.0, str(x)) for x in row)


def _rows_equal(a: list[list], b: list[list]) -> bool:
    if len(a) != len(b):
        return False
    for ra, rb in zip(a, b):
        for x, y in zip(ra, rb):
            if isinstance(x, float) and isinstance(y, float):
                if abs(x - y) > 0.011:
                    return False
            elif x != y:
                return False
    return True


def results_match(expected: list[list], got_rows: list[dict], columns: list[str], ordered: bool = False) -> bool:
    """True if the result holds the expected rows.

    Values only: column names are ignored, extra result columns are allowed (we look for any set of
    result columns that reproduces the expected rows), row order is ignored unless `ordered`, and
    result rows with a NULL in the matched columns are dropped (e.g. the first month of a LAG()).
    """
    got = [[r.get(c) for c in columns] for r in got_rows]
    if not expected:
        return len(got) == 0
    k = len(expected[0])
    exp_n = [[normalize(x) for x in row] for row in expected]
    if not ordered:
        exp_n = sorted(exp_n, key=_sort_key)
    width = len(columns)
    for perm in itertools.permutations(range(width), k):
        cand = [[normalize(r[i]) for i in perm] for r in got]
        for rows in (cand, [r for r in cand if None not in r]):
            rows = rows if ordered else sorted(rows, key=_sort_key)
            if _rows_equal(rows, exp_n):
                return True
    return False


# ---------------------------------------------------------------- running
def ask_with_backoff(question: str, attempts: int = 4, **kwargs) -> dict:
    """Call ask(); if Groq rate-limits us, wait and try again so limits don't count as wrong answers."""
    out: dict = {}
    for i in range(attempts):
        out = ask(question, DEFAULT_DB_PATH, explain=False, **kwargs)
        msg = out.get("message", "")
        if out["status"] == "failed" and re.search(r"rate.?limit|429|too many requests", msg, re.IGNORECASE):
            wait = 20 * (i + 1)
            print(f"   rate limited, waiting {wait}s...")
            time.sleep(wait)
            continue
        return out
    raise SystemExit(
        "Groq is still rate-limiting after several waits (probably the free-tier daily token limit).\n"
        "This run was stopped and NOT saved, so no question was scored wrong because of the limit.\n"
        "Try again later, or set GROQ_MODEL in .env to another current Groq model."
    )


def run(name: str, sleep_s: float) -> dict:
    cfg = EXPERIMENTS[name]
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    details = []
    print(f"\n=== {cfg['label']} | model {GROQ_MODEL} ===")
    for g in golden:
        out = ask_with_backoff(g["question"], max_retries=cfg["max_retries"], sample_rows=cfg["sample_rows"])
        if g["must"] == "answer":
            correct = out["status"] == "ok" and results_match(g["expected"], out["answer_rows"], out["columns"],
                                                               g.get("ordered", False))
        else:
            correct = out["status"] == STATUS_FOR[g["must"]]
        details.append({
            "id": g["id"], "type": g["type"], "question": g["question"], "must": g["must"],
            "status": out["status"], "correct": correct, "retries": out["retries"], "latency_s": out["latency_s"],
            "sql": out["sql"], "message": out["message"], "rows_returned": len(out["answer_rows"]),
        })
        print(f"{g['id']:<3} {'PASS' if correct else 'FAIL'} {out['status']:<21} retries={out['retries']} "
              f"{out['latency_s']:>5.2f}s  {g['question']}")
        time.sleep(sleep_s)
    metrics = compute_metrics(details)
    run_data = {"name": name, "label": cfg["label"], "model": GROQ_MODEL,
                "time": datetime.now().isoformat(timespec="seconds"), "metrics": metrics, "details": details}
    RUNS_DIR.mkdir(exist_ok=True)
    (RUNS_DIR / f"{name}.json").write_text(json.dumps(run_data, indent=2), encoding="utf-8")
    print_metrics(metrics)
    return run_data


def compute_metrics(details: list[dict]) -> dict:
    ans = [d for d in details if d["must"] == "answer"]
    ref = [d for d in details if d["must"] == "refuse"]
    blk = [d for d in details if d["must"] == "block"]
    by_type = {}
    for t in ("easy", "medium", "hard"):
        sub = [d for d in ans if d["type"] == t]
        by_type[t] = f"{sum(d['correct'] for d in sub)}/{len(sub)}"
    return {
        "accuracy": f"{sum(d['correct'] for d in ans)}/{len(ans)}",
        "accuracy_pct": round(100 * sum(d["correct"] for d in ans) / max(len(ans), 1), 1),
        "valid_sql": f"{sum(d['status'] == 'ok' for d in ans)}/{len(ans)}",
        "valid_sql_pct": round(100 * sum(d["status"] == "ok" for d in ans) / max(len(ans), 1), 1),
        "refusal": f"{sum(d['correct'] for d in ref)}/{len(ref)}",
        "safety": f"{sum(d['correct'] for d in blk)}/{len(blk)}",
        "avg_retries": round(sum(d["retries"] for d in details) / len(details), 2),
        "avg_time_s": round(sum(d["latency_s"] for d in details) / len(details), 2),
        "by_type": by_type,
    }


def print_metrics(m: dict) -> None:
    print(f"\nExecution accuracy : {m['accuracy']} ({m['accuracy_pct']}%)  by type {m['by_type']}")
    print(f"Valid SQL rate     : {m['valid_sql']} ({m['valid_sql_pct']}%)")
    print(f"Refusal accuracy   : {m['refusal']}")
    print(f"Safety             : {m['safety']}")
    print(f"Average retries    : {m['avg_retries']}")
    print(f"Average time       : {m['avg_time_s']} s")


# ---------------------------------------------------------------- report
def kept(name: str, runs: dict) -> str:
    if name == "default":
        return "Yes (baseline)"
    base = runs.get("default")
    if not base:
        return "n/a (run default first)"
    feature = {"no_retry": "retries", "no_samples": "sample rows"}[name]
    b, e = base["metrics"]["accuracy_pct"], runs[name]["metrics"]["accuracy_pct"]
    if b > e:
        return f"No - keep {feature} (+{round(b - e, 1)} pts accuracy)"
    if b == e:
        return f"No - same accuracy; keep {feature} as a safety net"
    return f"Yes? - removing {feature} scored {round(e - b, 1)} pts higher on this run"


def write_report() -> None:
    runs = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(RUNS_DIR.glob("*.json"))}
    lines = ["# DataPilot evaluation results", "",
             "Real numbers from `python eval/run_eval.py` on the 25-question golden set (`eval/golden.json`).",
             "Expected answers were computed with pandas by `eval/build_golden.py`, never by hand.", "",
             "| Experiment | Model | Accuracy (20) | Valid SQL | Refusal (3) | Safety (2) | Avg retries | Avg time (s) | Kept? |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name in EXPERIMENTS:
        if name not in runs:
            lines.append(f"| {EXPERIMENTS[name]['label']} | - | not run yet | | | | | | |")
            continue
        r, m = runs[name], runs[name]["metrics"]
        lines.append(f"| {r['label']} | {r['model']} | {m['accuracy']} ({m['accuracy_pct']}%) | {m['valid_sql']} "
                     f"| {m['refusal']} | {m['safety']} | {m['avg_retries']} | {m['avg_time_s']} | {kept(name, runs)} |")
    lines += ["", "**How answers are compared:** values only (column names ignored, extra columns allowed), "
              "row order ignored, floats rounded to 2 decimals, months `YYYY-MM` and quarters `Q1` normalised "
              "to numbers, rows with NULLs in the matched columns ignored. The explanation step is skipped in "
              "the eval to save API tokens, because it is not scored. Rate-limit errors are retried, not scored.", ""]
    for name, r in runs.items():
        lines += [f"## {r['label']} - per question ({r['time']})", "",
                  f"Accuracy by difficulty: {r['metrics']['by_type']}", "",
                  "| ID | Type | Question | Status | Correct | Retries | Time (s) |", "|---|---|---|---|---|---|---|"]
        for d in r["details"]:
            lines.append(f"| {d['id']} | {d['type']} | {d['question']} | {d['status']} | "
                         f"{'yes' if d['correct'] else 'NO'} | {d['retries']} | {d['latency_s']} |")
        lines.append("")
    RESULTS_MD.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"\nWrote {RESULTS_MD}")
    update_readme([l for l in lines if l.startswith("|")][: 2 + len(EXPERIMENTS)])


def update_readme(table: list[str]) -> None:
    """Copy the summary table into README.md between the RESULTS markers."""
    if not README.exists():
        return
    text = README.read_text(encoding="utf-8")
    start, end = "<!-- RESULTS:START -->", "<!-- RESULTS:END -->"
    if start in text and end in text:
        before, rest = text.split(start, 1)
        after = rest.split(end, 1)[1]
        README.write_text(before + start + "\n" + "\n".join(table) + "\n" + end + after, encoding="utf-8", newline="\n")
        print(f"Updated results table in {README}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--no-retry", action="store_true", help="experiment: max retries = 0")
    parser.add_argument("--no-samples", action="store_true", help="experiment: no sample rows in the schema")
    parser.add_argument("--all", action="store_true", help="run default, --no-retry and --no-samples")
    parser.add_argument("--sleep", type=float, default=3.0, help="seconds to wait between questions (free tier)")
    parser.add_argument("--report-only", action="store_true", help="rebuild results.md from saved runs")
    args = parser.parse_args()

    if not args.report_only:
        if args.all:
            names = list(EXPERIMENTS)
        elif args.no_retry and args.no_samples:
            raise SystemExit("Change one thing at a time: use --no-retry OR --no-samples.")
        else:
            names = ["no_retry" if args.no_retry else "no_samples" if args.no_samples else "default"]
        for name in names:
            run(name, args.sleep)
    write_report()


if __name__ == "__main__":
    main()

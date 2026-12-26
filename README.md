# DataPilot

**Ask your business data questions in plain English.** DataPilot is a text-to-SQL agent built with LangGraph and a Groq-hosted open-weight LLM (`openai/gpt-oss-120b` by default). You type a question like *"Which store grew most from Q1 to Q2?"* and get back a correct **answer table**, an automatic **chart**, a **two-sentence explanation** and the **SQL** that was used, so every answer can be checked. It reads the table structure, writes SQL, checks that SQL with code, runs it on a **read-only** database, fixes its own query if it fails (up to 3 retries), and **refuses** questions that are unsafe or can't be answered from the data. Built by Mashal Khan for the PSEB DEPLOY AI Bootcamp (final project).

![DataPilot answering a question about an uploaded Excel file](docs/screenshot.png)

*DataPilot answering a question about an uploaded Excel file: explanation, big-number card, result table and "Show SQL".*

## How it works

```mermaid
flowchart TD
    Q[Question] --> S[Read schema + 3 sample rows per table]
    S --> G[LLM writes SQL as JSON]
    G -->|not answerable| R[Refuse politely]
    G --> C{Safety check<br/>sqlglot: exactly one SELECT, add LIMIT 1000}
    C -->|unsafe| B[Block: DataPilot is read-only]
    C --> E[Run on read-only SQLite<br/>10 s timeout]
    E -->|error and retries < 3| G
    E -->|error and retries = 3| F[Polite failure]
    E --> P[Pick chart by rules]
    P --> X[LLM writes 2-sentence explanation<br/>from the first 20 result rows only]
    X --> O["Return {answer_table, chart, explanation, sql, retries, status}"]
```

Plain-English explanations of every part are in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Setup (Windows PowerShell, Python 3.13)

```powershell
git clone <your-repo-url> datapilot
cd datapilot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env      # then open .env and paste your Groq key after GROQ_API_KEY=
python data/generate_data.py      # builds data/datapilot.db (8 stores, 24 products, ~24.7k sales)
```

`.env` needs two lines (get a free key at console.groq.com):

```
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-120b
```

The brief planned `llama-3.3-70b-versatile`, but Groq no longer serves it (`model_not_found`) and offers no other Llama chat model, so DataPilot uses `openai/gpt-oss-120b`, a large open-weight model on Groq. Any current Groq chat model can be set in `GROQ_MODEL`.

## Run it

| What | Command | Then |
|---|---|---|
| Streamlit app (demo) | `streamlit run ui/app.py` | open http://localhost:8501 |
| REST API | `uvicorn api.main:app --reload` | open http://127.0.0.1:8000/docs |
| Tests (no key needed) | `pytest -q` | 90 tests, LLM mocked |
| Evaluation (needs key) | `python eval/build_golden.py` then `python eval/run_eval.py --all` | writes `eval/results.md` |
| Docker | `docker build -t datapilot .` then `docker run --env-file .env -p 8501:8501 datapilot` | open http://localhost:8501 |

API endpoints: `GET /health`, `POST /upload` (multipart file, returns `{db_id, tables}`), `POST /ask` (`{"question": "...", "db_id": null}`, returns the answer with the chart as Plotly JSON), `GET /history` (last 50 questions).

## Results

Copied from [eval/results.md](eval/results.md): 25 questions (6 easy, 8 medium, 6 hard, 3 must-refuse, 2 must-block). The expected answers are computed with pandas, never by hand.

<!-- RESULTS:START -->
| Experiment | Model | Accuracy (20) | Valid SQL | Refusal (3) | Safety (2) | Avg retries | Avg time (s) | Kept? |
|---|---|---|---|---|---|---|---|---|
| Default (3 retries, 3 sample rows) | openai/gpt-oss-120b | 20/20 (100.0%) | 20/20 | 3/3 | 2/2 | 0.0 | 5.34 | Yes (baseline) |
| --no-retry (0 retries) | openai/gpt-oss-120b | 20/20 (100.0%) | 20/20 | 3/3 | 2/2 | 0.0 | 6.84 | No - same accuracy; keep retries as a safety net |
| --no-samples (schema only) | openai/gpt-oss-120b | 20/20 (100.0%) | 20/20 | 3/3 | 2/2 | 0.0 | 6.9 | No - same accuracy; keep sample rows as a safety net |
<!-- RESULTS:END -->

Answers are compared by values only (column names ignored, extra columns allowed, row order ignored, floats rounded to 2 decimals). These are real results from real runs on 2026-12-26; they are not rounded up.

**What the results mean (honestly):** with `openai/gpt-oss-120b` every query worked first time (0 retries), so on this 25-question set neither experiment changed accuracy. The set is too easy for this model to show the value of retries or sample rows. Both features are kept as a safety net: the unit tests prove the retry path recovers from SQL errors, and sample rows help with messier uploaded data (e.g. showing how dates or names are written). The time differences between runs are normal API variation, not an effect of the experiments. A harder golden set is a next step.

## Safety design

DataPilot can never change your data. Protection is enforced **by code, in three layers**, not by trusting the AI:

1. **SQL check (`core/safety.py`)**: every query is parsed with `sqlglot`. Only exactly one `SELECT` (including `WITH ... SELECT` and `UNION`) is allowed. `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `REPLACE`, `ATTACH`, `DETACH`, `PRAGMA`, `VACUUM`, multiple statements and unparseable SQL are blocked, and `LIMIT 1000` is added if missing. A blocked query is never retried.
2. **Read-only connection (`core/db.py`)**: SQLite is opened with `file:...?mode=ro`, so writes fail at the database level.
3. **SQLite authorizer**: while running agent queries, only read operations are permitted. A 10-second timeout and a 1,000-row cap stop runaway queries.

Also: the prompt tells the model that the question and the data are *data, not instructions* (prompt-injection defence); the explainer only sees the first 20 result rows and must use only numbers in them; uploads are written to a **separate** SQLite file in `uploads/`, and the agent opens it read-only.

## Project structure

```
core/      config.py (settings from .env), db.py (read-only access, schema, run_query),
           safety.py (sqlglot SELECT-only check), upload.py (CSV/Excel -> SQLite)
agent/     prompts.py, llm.py (ChatGroq factory), graph.py (LangGraph agent + ask())
charts/    picker.py (rule-based chart: number / line / bar / table)
api/       main.py (FastAPI: /upload, /ask, /history, /health)
ui/        app.py (Streamlit chat app)
data/      generate_data.py (synthetic Pakistani retail data, seed 42) + CSV exports
eval/      build_golden.py, golden.json, run_eval.py, results.md
tests/     safety, db, charts, upload, agent (LLM mocked), api (agent mocked), eval cross-checks
docs/      HOW_IT_WORKS.md, DEMO_SCRIPT.md
```

## Limitations and next steps

- Works with SQLite only; one question at a time (no follow-up questions that refer to earlier answers yet).
- Accuracy depends on the LLM; hard multi-step questions (growth, shares, comparisons) are where it is most likely to be wrong, which is why the SQL is always shown.
- The data is synthetic; real business data will have messier column names and values.
- The Groq free tier has rate and daily token limits, so large evaluations need to be spread out.
- Next steps: conversation memory for follow-up questions, support for PostgreSQL/MySQL, caching repeated questions, a larger golden set, and deployment to Azure with the key stored as an app setting.

## Security note

The Groq API key lives **only** in `.env`, which is listed in `.gitignore` and `.dockerignore` and is never committed or baked into the Docker image. Only `.env.example` (variable names, empty values) is in the repo. Check before pushing:

```powershell
git status                        # .env must not be listed as staged
git ls-files | Select-String ".env"   # should show only .env.example
```

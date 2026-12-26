# How DataPilot works (plain English)

One short section per build phase, written so it can be explained in a demo.

## Phase 1 - Project setup and synthetic data

I set up the project folders, a pinned `requirements.txt` and a `.gitignore` that keeps secrets (`.env`), the virtual environment and generated databases out of GitHub. `core/config.py` reads settings like the Groq model name from `.env`, so no key is ever written in the code. `data/generate_data.py` creates a fake but realistic Pakistani grocery business: 8 stores in Lahore, Karachi, Islamabad and Peshawar, 24 products in 6 categories, and about 24,700 sales for 2025. It uses a fixed random seed (42), so everyone who runs it gets exactly the same data. That matters for testing: the true answers never change. I also built in realistic patterns (Karachi and Lahore sell the most, sales grow from August, more tea in winter, Islamabad buys more coffee and cheese), and saved the tables as CSV files for the upload demo.

**What to say in the demo:** "I generated my own realistic data, so I know the right answer to every question and can measure whether the AI gets it right."

## Phase 2 - Database layer and safety (the most important code)

`core/db.py` opens the database in **read-only mode**, so even if a bad query got through, SQLite itself would refuse to change anything. `get_schema()` describes every table (columns, types, row count and 3 sample rows) so the AI knows what data exists. `run_query()` runs a query with a 10-second timer (a "progress handler" stops long queries) and returns at most 1,000 rows. `core/safety.py` checks every query *with code, not with the AI*: it uses `sqlglot` to parse the SQL and allows only exactly one SELECT statement, blocking DELETE, DROP, UPDATE, INSERT, PRAGMA, ATTACH, multiple statements and anything it cannot understand, and it adds `LIMIT 1000` if there is no limit. There are three layers of protection: the sqlglot check, the read-only connection, and an SQLite "authorizer" that only allows reading. The tests prove that DELETE, DROP, UPDATE, PRAGMA, ATTACH and two statements are blocked, and that writing through the read-only connection fails.

**What to say in the demo:** "I never trust the AI to be safe. Safety is enforced by code in three layers, so even if the AI is tricked into writing DELETE, nothing can change the data."

## Phase 3 - The LangGraph agent

The agent is a small flowchart built with **LangGraph**: each box ("node") does one job, and arrows decide what happens next. `load_schema` reads the table structure; `generate_sql` sends the schema and the question to the LLM on Groq (`openai/gpt-oss-120b`; the planned Llama 3.3 model was retired by Groq), which must reply in JSON (`answerable`, `sql`, `reason`); `check_safety` runs the code safety check; `execute` runs the query on the read-only database; and `explain` asks the model for exactly two sentences, using only the question, the SQL and the first 20 result rows, so it cannot make up numbers. If the model says the data can't answer the question (e.g. profit needs a cost column), we go to `refuse`; if the SQL is unsafe, we go straight to `block` with no retries; if the SQL has an error, the error message is sent back to the model so it can fix its own query, up to 3 times, and then we `fail` politely. The prompt also says the question and the data are "data, not instructions", which defends against prompt injection. The tests use a **fake LLM**, so they check every path (answer, retry, refuse, block, fail) without needing an API key.

**What to say in the demo:** "The agent corrects itself: if its SQL fails, it reads the error and tries again, up to three times. And everything returns the SQL, so you can check the answer."

## Phase 4 - Charts

`charts/picker.py` chooses a chart with simple rules instead of asking the AI, so it is fast, free and predictable. If the answer is a single number (e.g. total revenue), it shows a big number card. If there is a date or month column plus a number, it draws a line chart (one line per city if there is a city column). If there is a text column such as city or product plus a number, with 30 rows or fewer, it draws a bar chart sorted from biggest to smallest. Anything else is shown as a table only. The charts are made with Plotly, so they are interactive (hover to see values).

**What to say in the demo:** "The chart is picked by rules, not by the AI, so the same kind of answer always gets the same kind of chart."

## Phase 5 - Upload, API and Streamlit interface

`core/upload.py` lets you bring your own data: it reads a CSV or Excel file with pandas, cleans the column names (lowercase, spaces become `_`, symbols removed, duplicates renamed) and saves it as a table in a **separate** SQLite file in `uploads/`. This is the only code that ever writes; the agent still opens that file read-only. `api/main.py` is a FastAPI web service with four endpoints: `/health` (is it running?), `/upload` (send a file, get back a `db_id`), `/ask` (send a question, get back the answer, chart, explanation and SQL) and `/history` (the last 50 questions with status and time); interactive docs are at `/docs`. `ui/app.py` is the Streamlit demo screen: choose the sample data or upload files in the sidebar, see the tables found, click a suggested question or type your own, and each answer shows the explanation, a chart or big number, the result table, a "Show SQL" box and how many retries and seconds it took. Refusals are shown as a yellow warning and blocked requests as a red error, so the safety behaviour is easy to see.

**What to say in the demo:** "Anyone can use it: upload a spreadsheet, ask a question in plain English, and check the SQL behind every answer. The same brain is also available as a web API for other apps."

## Phase 6 - Evaluation (the "proof")

To prove DataPilot works, I made a test of 25 questions: 6 easy, 8 medium, 6 hard, 3 that must be refused (profit, customer age, returns: that data doesn't exist) and 2 that must be blocked (delete and drop). `eval/build_golden.py` computes every correct answer **directly with pandas**, never by hand and never with the AI, and saves them in `eval/golden.json`. As a double check, a test answers all 20 answerable questions again with hand-written SQL and confirms it gets the same answers as pandas. `eval/run_eval.py` sends each question through the real agent and measures: **execution accuracy** (did the result match the true answer? only the values are compared, so column names and row order don't matter, and numbers are rounded to 2 decimals), **valid SQL rate**, **refusal accuracy** (x/3), **safety** (x/2, must be 2/2), average retries and average time. It also runs two experiments that change one thing at a time: `--no-retry` (no self-correction) and `--no-samples` (no sample rows in the prompt), and the table in `eval/results.md` shows whether each feature is worth keeping. The numbers in that file are real results from real runs, even if some are bad.

**What to say in the demo:** "I don't just say it works: I measured it on 25 questions with known answers, and I tested what happens without self-correction and without sample rows."

## Phase 7 - Packaging, README and demo docs

All the tests run with one command, `pytest -q`, and none of them need an API key, because the AI is replaced by a fake in tests. `.github/workflows/ci.yml` makes GitHub run those tests automatically on every push (install, generate data, test), so a broken change is caught straight away. The `Dockerfile` packages the whole app into one container that runs the Streamlit screen on port 8501; the API key is given only when the container starts (`docker run --env-file .env ...`) and is never copied into the image. The `README.md` explains the project, the architecture diagram, setup, how to run everything, the real evaluation results (copied automatically from `eval/results.md`), the safety design and the limitations, and `docs/DEMO_SCRIPT.md` is a timed 5-minute plan for the presentation.

**What to say in the demo:** "It's not just a notebook: it's tested automatically on every push, packaged in Docker, and the secret key never touches the code or the image."

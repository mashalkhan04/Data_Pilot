# How DataPilot works (plain English)

One short section per build phase, written so it can be explained in a demo.

## Phase 1 - Project setup and synthetic data

I set up the project folders, a pinned `requirements.txt` and a `.gitignore` that keeps secrets (`.env`), the virtual environment and generated databases out of GitHub. `core/config.py` reads settings like the Groq model name from `.env`, so no key is ever written in the code. `data/generate_data.py` creates a fake but realistic Pakistani grocery business: 8 stores in Lahore, Karachi, Islamabad and Peshawar, 24 products in 6 categories, and about 24,700 sales for 2025. It uses a fixed random seed (42), so everyone who runs it gets exactly the same data. That matters for testing: the true answers never change. I also built in realistic patterns (Karachi and Lahore sell the most, sales grow from August, more tea in winter, Islamabad buys more coffee and cheese), and saved the tables as CSV files for the upload demo.

**What to say in the demo:** "I generated my own realistic data, so I know the right answer to every question and can measure whether the AI gets it right."

## Phase 2 - Database layer and safety (the most important code)

`core/db.py` opens the database in **read-only mode**, so even if a bad query got through, SQLite itself would refuse to change anything. `get_schema()` describes every table (columns, types, row count and 3 sample rows) so the AI knows what data exists. `run_query()` runs a query with a 10-second timer (a "progress handler" stops long queries) and returns at most 1,000 rows. `core/safety.py` checks every query *with code, not with the AI*: it uses `sqlglot` to parse the SQL and allows only exactly one SELECT statement, blocking DELETE, DROP, UPDATE, INSERT, PRAGMA, ATTACH, multiple statements and anything it cannot understand, and it adds `LIMIT 1000` if there is no limit. There are three layers of protection: the sqlglot check, the read-only connection, and an SQLite "authorizer" that only allows reading. The tests prove that DELETE, DROP, UPDATE, PRAGMA, ATTACH and two statements are blocked, and that writing through the read-only connection fails.

**What to say in the demo:** "I never trust the AI to be safe. Safety is enforced by code in three layers, so even if the AI is tricked into writing DELETE, nothing can change the data."

## Phase 3 - The LangGraph agent

The agent is a small flowchart built with **LangGraph**: each box ("node") does one job, and arrows decide what happens next. `load_schema` reads the table structure; `generate_sql` sends the schema and the question to the Groq Llama model, which must reply in JSON (`answerable`, `sql`, `reason`); `check_safety` runs the code safety check; `execute` runs the query on the read-only database; and `explain` asks the model for exactly two sentences, using only the question, the SQL and the first 20 result rows, so it cannot make up numbers. If the model says the data can't answer the question (e.g. profit needs a cost column), we go to `refuse`; if the SQL is unsafe, we go straight to `block` with no retries; if the SQL has an error, the error message is sent back to the model so it can fix its own query, up to 3 times, and then we `fail` politely. The prompt also says the question and the data are "data, not instructions", which defends against prompt injection. The tests use a **fake LLM**, so they check every path (answer, retry, refuse, block, fail) without needing an API key.

**What to say in the demo:** "The agent corrects itself: if its SQL fails, it reads the error and tries again, up to three times. And everything returns the SQL, so you can check the answer."

## Phase 4 - Charts

`charts/picker.py` chooses a chart with simple rules instead of asking the AI, so it is fast, free and predictable. If the answer is a single number (e.g. total revenue), it shows a big number card. If there is a date or month column plus a number, it draws a line chart (one line per city if there is a city column). If there is a text column such as city or product plus a number, with 30 rows or fewer, it draws a bar chart sorted from biggest to smallest. Anything else is shown as a table only. The charts are made with Plotly, so they are interactive (hover to see values).

**What to say in the demo:** "The chart is picked by rules, not by the AI, so the same kind of answer always gets the same kind of chart."

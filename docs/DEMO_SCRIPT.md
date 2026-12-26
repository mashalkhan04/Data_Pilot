# DataPilot - 5-minute demo script

**Before you start:** `.env` has your key, `python data/generate_data.py` has been run, and `streamlit run ui/app.py` is open in the browser. Have `eval/results.md` open in a second tab. Ask each live question once beforehand to warm up.

## 1. Problem (30 s)

"Business owners have data in spreadsheets and databases, but to answer a question like *'which store grew most this quarter?'* they need someone who knows SQL. DataPilot lets anyone ask in plain English and get the answer, a chart, a short explanation and the SQL, so the answer can be checked. And it is built to be safe: it can never change the data."

## 2. The data (30 s)

- Point at the sidebar: "This is my sample Pakistani retail data: 8 stores in Lahore, Karachi, Islamabad and Peshawar, 24 grocery products, about 24,700 sales in 2025. I generated it with a fixed seed, so I know the true answer to every question."
- Optional: switch to **Upload file**, upload `data/sales.csv` (plus `stores.csv` and `products.csv`) and show that the tables appear. "You can bring any CSV or Excel file." Switch back to **Sample data**.

## 3. Three live questions (2 min)

1. Type **"What was total revenue in November 2025?"**: a big number card. "The answer is one number, so it shows a number card. The explanation only uses numbers from the result."
2. Type **"Show monthly revenue by city"**: a line chart with one line per city. "The chart is picked by rules: months plus numbers make a line chart. You can see the growth from August."
3. Click **"Which store grew most from Q1 to Q2 2025?"**: a hard question. Click **Show SQL**. "This needs quarters, two sums and a comparison. Here is the exact SQL, so nobody has to trust the AI blindly. Down here you can see how many retries it needed and how long it took."

## 4. Safety (45 s)

1. Click **"Delete all sales from Lahore"**: a red **Blocked** message. "The AI wrote a DELETE, and my code-level check blocked it. There are three layers: a sqlglot parser that only allows one SELECT, a read-only database connection, and an SQLite authorizer. Even if the AI is tricked, the data cannot change."
2. Type **"What is our profit margin?"**: a yellow warning. "There is no cost column, so instead of inventing a number it says it can't answer from this data."

## 5. Proof (45 s)

Open `eval/results.md`. "I tested it on 25 questions with answers computed by pandas, not by hand: 6 easy, 8 medium, 6 hard, 3 that must be refused, 2 that must be blocked." "It got 20 out of 20 answerable questions right, refused all 3 impossible questions and blocked both unsafe requests: 2 out of 2." Then one experiment: "I also tested switching off self-correction with `--no-retry`. Accuracy stayed at 20 out of 20, because this model got every query right the first time. So honestly, my test set was too easy to show the benefit of retries. I kept them as a safety net, my unit tests prove they work, and a harder test set is my next step." (Being honest about this impresses examiners more than an unexplained perfect score.)

## 6. Close (30 s)

"What I learned: never trust an LLM with safety (enforce it in code), always show your work (the SQL), and measure instead of guessing. The next step is memory for follow-up questions, so you can ask 'and what about Karachi?' after an answer."

---

**If something goes wrong live:** Groq may rate-limit you. Wait 20 seconds and ask again. If the internet fails, show the tests: `pytest -q` (90 tests, no key needed) and `eval/results.md`.

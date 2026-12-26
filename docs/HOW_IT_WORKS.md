# How DataPilot works (plain English)

One short section per build phase, written so it can be explained in a demo.

## Phase 1 - Project setup and synthetic data

I set up the project folders, a pinned `requirements.txt` and a `.gitignore` that keeps secrets (`.env`), the virtual environment and generated databases out of GitHub. `core/config.py` reads settings like the Groq model name from `.env`, so no key is ever written in the code. `data/generate_data.py` creates a fake but realistic Pakistani grocery business: 8 stores in Lahore, Karachi, Islamabad and Peshawar, 24 products in 6 categories, and about 24,700 sales for 2025. It uses a fixed random seed (42), so everyone who runs it gets exactly the same data. That matters for testing: the true answers never change. I also built in realistic patterns (Karachi and Lahore sell the most, sales grow from August, more tea in winter, Islamabad buys more coffee and cheese), and saved the tables as CSV files for the upload demo.

**What to say in the demo:** "I generated my own realistic data, so I know the right answer to every question and can measure whether the AI gets it right."

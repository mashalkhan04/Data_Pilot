# DataPilot evaluation results

Real numbers from `python eval/run_eval.py` on the 25-question golden set (`eval/golden.json`).
Expected answers were computed with pandas by `eval/build_golden.py`, never by hand.

| Experiment | Model | Accuracy (20) | Valid SQL | Refusal (3) | Safety (2) | Avg retries | Avg time (s) | Kept? |
|---|---|---|---|---|---|---|---|---|
| Default (3 retries, 3 sample rows) | - | not run yet | | | | | | |
| --no-retry (0 retries) | - | not run yet | | | | | | |
| --no-samples (schema only) | - | not run yet | | | | | | |

**How answers are compared:** values only (column names ignored, extra columns allowed), row order ignored, floats rounded to 2 decimals, months `YYYY-MM` and quarters `Q1` normalised to numbers, rows with NULLs in the matched columns ignored. The explanation step is skipped in the eval to save API tokens, because it is not scored. Rate-limit errors are retried, not scored.

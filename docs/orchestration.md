# Orchestration and cost (Member 4)

## Run it

```bash
uv pip install -p .venv -r requirements.txt   # once
# data/dev_20240627/ must hold dev.json and dev_databases/ (or set BIRD_DIR)
cp .env.example .env                          # once, then add the two API keys

.venv/bin/python -m src.orchestration.run --smoke 10   # 10 questions, D and E, to results/smoke/
experiments/run_d_e.sh                                 # FULL RUN, then the plots
```

The full run can be stopped and repeated. Finished questions are skipped and
cached responses are reused. It exits with code 2 when a daily limit stops it:
run the same command again after the limit resets.

`python -m src.orchestration.plots` rebuilds `results/figures/` from every
`results/*.jsonl`, so files for A, B and C are picked up once they are there.
`python -m pytest` runs the tests without network access.

## How it works

| Step | Module | Rule |
| --- | --- | --- |
| Linking | `linking.py` | Member 3's `run_schema_linking`, with the evidence appended to the question. Invalid output falls back to the full schema. |
| Choosing k | `selection.py` | k=2 for one table. k=5 for 4+ tables, a join path of 3+, 60+ columns or failed linking. Otherwise k=3. Provisional until the EDA thresholds arrive. |
| Generation | `coordinator.py` | k calls in parallel, alternating model families. |
| Voting | `aggregator.py` | Failing queries are dropped and the rest grouped by set of rows, the equality BIRD scores with. Ties: non-empty result, then more model families, then lowest sample number. |
| Escalation | `escalation.py` | Unless more than half of the k samples agree, E asks the strong model with the full schema. The reason is logged. |

## Accounting

- Every HTTP request is one call. Failed attempts go under `retries` with zero
  tokens, because the providers report no usage for them.
- A cached response replays its original tokens, latency and failed attempts.
  E therefore reuses D's calls, and E's cost is D's cost plus escalation.
- `latency_s` is linking + the slowest candidate + escalation + SQL time. It
  excludes waits caused by free-tier limits, which a paid deployment would not have.
- Dollars use the list prices in `config.py`, read on 2026-12-14.
- A question that fails because of the network or a limit is left out and
  retried on the next run. It is never scored as wrong.

## Record format

The shared fields are `question_id, condition, sql, correct, tokens, cost,
latency_s, calls, models`. `tokens` is `{phase: {"in": n, "out": n}}` and `cost`
is `{phase: usd}`, where phase is `linking`, `generation`, `retries` or
`escalation`. Optional fields the analysis also uses: `difficulty`,
`calls_by_phase`, `escalated`. `records.append()` checks a record and writes it.

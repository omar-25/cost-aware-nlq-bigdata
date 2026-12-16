# Member 2. BIRD Dev baselines

Condition A uses the strong model and Condition B uses the cheap model. Each pair gets the same question, evidence, full database schema, and prompt. The runner compares execution results using the official BIRD row-set policy. It retains Pipeline Core's read-only execution and per-query timeouts. [BIRD Dev execution evaluator](https://github.com/AlibabaResearch/DAMO-ConvAI/blob/main/bird/llm/src/evaluation.py)

## Archived run

Groq returned HTTP 429 in Condition A, which paused the paired run. Both conditions finished the same first 299 of the 500 shared IDs, with 201 pending in each. The [completed subset](../experiments/completed_subset_ids.json) lists those 299 IDs in journal order. The [original 500-question subset](../experiments/subset_ids.json) remains the input for the full runner.

| Condition | Groq model | Correct / completed | Execution accuracy on completed rows | Total observed tokens | Estimated list cost (USD) | Mean LLM latency | Execution failures |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A | `openai/gpt-oss-120b` | 169 / 299 | 56.52% | 341,656 | $0.14434424 | 879.53 ms | 4 / 299 (1.34%) |
| B | `openai/gpt-oss-20b` | 171 / 299 | 57.19% | 345,092 | $0.07511736 | 622.81 ms | 5 / 299 (1.67%) |

In both conditions, gold SQL for question IDs `575`, `577`, and `701` exceeded the 30-second SQLite timeout. The archived accuracy counts those rows in its denominator and marks them `reference_failed`. The remaining execution failures are one prediction failure in A and two in B. There were no generation failures among the completed rows. The CSV reports four paused requests for Condition A. Actual charges are unavailable. [Condition A JSONL](../results/condition_a.jsonl) · [Condition B JSONL](../results/condition_b.jsonl) · [Baseline summary CSV](../results/baseline_summary.csv)

## Run in Colab

1. Upload `notebooks/member2_pipeline.ipynb` to Colab. Put the approved full BIRD Dev `dev.json` and its extracted `dev_databases/` into `MyDrive/bird_pipeline/`. Change `team_dir` and the individual paths in the notebook if your files live elsewhere. Use the 1,534-record Dev release with explicit integer `question_id` fields. [BIRD Dev release](https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106)
2. Run setup to clone or update `feat/pipeline-core` directly from GitHub and install `requirements.txt`. Pipeline Core uses Python 3.11+ and the provider client uses `requests` for HTTP.
3. Add `GROQ_API_KEY` to Colab Secrets and grant the notebook access. For a Gemini model, add `GEMINI_API_KEY` or `GOOGLE_API_KEY` and grant access. For local runs the same keys can be supplied as environment variables. Confirm that each selected model is available to your account. [Groq model catalog and pricing](https://console.groq.com/docs/models) · [Gemini API keys](https://ai.google.dev/gemini-api/docs/api-key)
4. Review the `strong` and `cheap` settings. The notebook examples use `openai/gpt-oss-120b` and `openai/gpt-oss-20b` on Groq. To use Gemini, construct a `ModelConfig("gemini", model_id, ...)` for either condition. Set the model's input and output list prices in USD per million tokens for cost estimates. Prices can be omitted when you have no applicable quote. [Groq model catalog and pricing](https://console.groq.com/docs/models) · [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing)
5. Run the smoke cell. It validates all 500 shared IDs before sending the first two to both models. Review the statuses and generated SQL in `member2_baselines/smoke/`, then run the full-subset cell. The full outputs live in `member2_baselines/full/`. Both runs use the same persistent `member2_baselines/response_cache/` folder.

The canonical [shared subset](../experiments/subset_ids.json) is byte-for-byte the teammate's original file. It contains exactly 500 unique integer IDs. Both conditions use them in file order. The runner looks up each ID by the dataset's explicit `question_id` field before applying a smoke limit. A dataset with missing or duplicate question IDs fails validation. SQLite databases use the layout `dev_databases/<db_id>/<db_id>.sqlite`.

## Reusable API and resumption

`src.pipeline.LLMClient(ModelConfig(...), cache=ResponseCache(...)).generate_sql(prompt)` returns one candidate and provider telemetry. Both providers use `requests` to address the HTTP 403 encountered with the earlier Colab transport. A provider response of HTTP 403 still surfaces as a configuration error. The clients accept plain SQL and one SQL code block. They use up to three HTTP attempts by default with bounded backoff and respect `Retry-After`. When the provider asks for a longer wait than the configured retry budget, the runner pauses. [Groq rate limits](https://console.groq.com/docs/rate-limits) · [Gemini response format](https://ai.google.dev/api/generate-content)

`experiments.pipeline_baselines.run_baselines(...)` is the same entry point on Colab and locally. It accepts the dataset JSON path, SQLite root, output and cache directories, two `ModelConfig` objects, and optional run settings. The optional `subset_path` accepts a copy only if it has the exact shared IDs in the same order. Omit `limit` to run all 500. See the notebook settings cell for a complete example.

Run setup, smoke, and full with the same inputs and directories to resume after a disconnect. The manifest checks the question file, shared subset fingerprint, chosen IDs, model settings, database file metadata, and evaluation settings. The runner skips completed questions, repairs an incomplete last output line, and uses cached SQL to recover a reply saved before an interruption. Persistent provider failures pause the run without scoring the affected question. If a request was attempted, its telemetry goes to `paused_attempts.jsonl`. Fix the credential or quota issue, then rerun to retry that question. Use one writer per output directory and start a new directory when changing inputs or models. If a disconnect occurs before the successful response reaches the cache, retrying may require a new API call.

Resume the 299-question run using its original Drive output directory, manifest, and cache. The repository's three archived result files are the published snapshot. Notebook runs write to Drive.

## Outputs and measurement

- `condition_a.jsonl` and `condition_b.jsonl` have one completed row per question. Each row includes the generated SQL, execution verdict, provider and model, prompt hash, token counts, latency, and API call counts. A failed generation can leave SQL null. Reference failures and incorrect SQL are reported separately.
- `baseline_summary.csv` reports `smoke` or `full` mode, completion status, expected/completed/pending counts, any pause reason, execution accuracy, failure rates, observed tokens, estimated list-price cost, average LLM latency, and cache and call counts per condition. Accuracy is the proportion correct among completed rows, including scored failures in the denominator. A partial accuracy covers completed rows only. Report a full baseline only when both conditions have 500 completed rows.
- Token counts come from the providers. Gemini output includes reported thinking tokens. Missing measurements stay null and are counted in the summary. The observed totals sum available measurements and may be partial. Average LLM latency uses the original generation time, including any retries and waits. SQL execution times are recorded separately.
- `api_call_count` tracks original request attempts for the result, including retries. Cached results replay source telemetry and have zero `live_api_call_count`. Paused calls are logged separately, included in the aggregate call counts, and available as `prior_paused_api_call_count` on the completed question row.
- `estimated_list_cost_usd` prices reported tokens at the configured standard rates. The estimate excludes free-tier credits, discounts, and any usage the API did not disclose on failed attempts. `actual_charge_usd` remains null because provider responses do not confirm billing. Check the provider account for actual charges, including whether free-tier usage was charged zero.

Run the automated suite from the repository root with `python -m unittest discover -s tests -v`. It uses synthetic SQLite databases and mocked provider responses.

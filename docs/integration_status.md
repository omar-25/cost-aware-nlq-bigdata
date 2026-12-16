# Integration status (checked 16 Dec 2026, after `git fetch --all`)

| Piece | Owner | Branch (last commit) | State |
| --- | --- | --- | --- |
| Prompt builder `src/pipeline/prompt_builder.py` | Member 2 | `feat/pipeline-core` (15 Dec) | Works. Its tests pass. Rebuilt all 598 A/B prompts from the local BIRD copy and every `prompt_sha256` matches, so the data and schema are the same here. |
| Model clients `src/pipeline/llm_client.py` (Groq, Gemini) | Member 2 | `feat/pipeline-core` | Works, tests pass (mocked). Retries internally, up to 3 attempts. Its cache key has no sample number, so repeated samples at temperature 0.7 from one model would all replay the first answer. The client cannot be used for voting unchanged. |
| Response cache `response_cache.py` | Member 2 | `feat/pipeline-core` | Works. Stores successes only. |
| SQL executor `sql_executor.py`, comparator, evaluator | Member 2 | `feat/pipeline-core` | Works. Read-only, 30 s per query, BIRD set comparison for A/B. Gold for questions 575, 577 and 701 times out at 30 s and is scored `reference_failed` (counted as wrong). |
| Condition A | Member 2 | `feat/pipeline-core` | **Partial: 299 of 500** (Groq 429 paused it). Strong model is **`openai/gpt-oss-120b` on Groq**, not Gemini. 169/299 correct. |
| Condition B | Member 2 | `feat/pipeline-core` | **Partial: 299 of 500**, `openai/gpt-oss-20b`. 171/299 correct. |
| A/B question set | Member 2 | `experiments/completed_subset_ids.json` | The first 299 IDs of `experiments/subset_ids.json`, in order. `subset_ids.json` is byte-identical to Member 1's and to the one on my branch. |
| Schema linking `schema_linking/` | Member 3 | `member-3-schema-linking` (12 Dec) | No change since I merged it on 14 Dec. Used by D/E via `src/orchestration/linking.py`. `tests/test_schema_extractor.py` fails (committed `data/test.db` already has the table). The other test files are print scripts with no assertions. `evaluate_dataset.py` and `analyze_all_databases.py` use `D:\` Mini-Dev paths. No history shared with `main`. |
| **Condition C** | ? | **none** | **Missing on every branch.** No code, no results. |
| EDA | Member 1 | `member1_results` (15 Dec) | Notebook, CSVs and PNGs. Orphan commit: no parent, shares no history with any branch. **No k thresholds**, so D/E still use my placeholders. No dashboard. |
| `main` | - | `main` (12 Dec) | Unchanged since the initial structure. |

Mismatch to settle before D/E are run: E's strong model is `gemini-3.8-flash` in my
config, but A used `openai/gpt-oss-120b`.

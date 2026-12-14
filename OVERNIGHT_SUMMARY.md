# Overnight summary: Member 4 (14 Dec 2026)

Branch `member-4-orchestration`, committed locally, **not pushed**. How it works and
how to run it: [docs/orchestration.md](docs/orchestration.md).

## What was checked

| Check | Result |
| --- | --- |
| Unit tests, no network (voting, tie-break, all-fail, escalation, retries, accounting, plots, dashboard) | 61 pass |
| Full pipeline on 10 real BIRD questions with **fake** models (`python -m tests.offline_smoke`) | Runs, 20 valid records. Plumbing only, not results |
| Gold SQL for all 500 subset questions | All run and are cached |
| **Smoke test with real models** | **Not run: no GROQ_API_KEY or GEMINI_API_KEY on this machine** |
| `experiments/run_d_e.sh` (full run) | Not run, syntax-checked only. Its three steps were each started separately; without keys or results, the runner and plot steps stop with a clear error |

The Groq and Gemini clients were tested against made-up responses only. The first
real call may expose a wrong parameter, so run the smoke test before the full run.

## Missing pieces I stood in for

- **Member 2 has pushed nothing.** `feat/pipeline-core` is the same commit as `main`.
  Prompt builder, model clients, cache and SQL executor are minimal working
  stand-ins in `src/orchestration/member2_fallback.py`; the contract is in `interfaces.py`.
- **Conditions A, B and C do not exist** in the repo. The plots accept their files when
  they arrive. They must use the same prompt builder, executor and linking wrapper as D and E.
- **Thresholds for k** are my placeholders; the plan takes them from the EDA.
- **Member 1's dashboard** does not exist. `dashboard/cost_views.py` runs alone or plugs
  in through `render(results_dir)`.

## Decisions to confirm

1. **Cheap model: `openai/gpt-oss-20b`, not Qwen or Llama.** On 14 Dec, Groq lists
   Llama-3.1-8B as enterprise-only with no price. Its only Qwen is a 27B at $0.80/$4.00
   per 1M tokens, dearer than Gemini 3.8 Flash, the strong model, at $0.75/$3.75.
   gpt-oss-20b is $0.17/$0.36. Change it in `src/orchestration/config.py`.
2. **Gemini models:** `gemini-3.1-flash-lite` (middle, also linking) and `gemini-3.8-flash` (strong).
3. **D includes linking.** The plan's table does not say so, but k depends on linking output.
4. **"Clear majority"** is more than half of all k samples, failures included. A lone
   surviving candidate therefore escalates.
5. **Escalation uses the full schema**, in case linking dropped a needed table.

## Things to know

- **`subset_ids.json` has 500 IDs; the plan says about 200.** Copied unchanged from
  Downloads. To use another list: `experiments/run_d_e.sh --subset FILE`.
- **The free tier cannot finish 500 questions by 15 Dec.** Estimated load on gpt-oss-20b:
  994 calls and 361K input tokens plus output. Groq's free cap is 1,000 requests and 200K
  tokens a day per organisation. (Estimate: real prompts at 4 characters per token, gold
  tables standing in for linking output.)
- Gemini's free limits are not published. The values in `config.py` are guesses; check AI Studio.
- Question 701's gold query takes over 5 minutes. Scoring it with BIRD's usual 30 s limit
  would fail it, so gold results are cached with a longer limit. Member 2 needs the same.
- Cache keys must include the sample number. With only model and prompt, as the plan says,
  all samples from one model would be identical.
- `results/` is git-ignored on `main`, so the JSONL files need another way to reach the team.

## Member 3's branch

- I merged it into my branch, locally, to import it. It shares **no history with `main`**,
  so merging it there needs `--allow-unrelated-histories` and conflicts on `.gitignore`.
- Its linking prompt has no evidence. My wrapper appends it; `evaluate_dataset.py` does not.
- It parses the reply with `json.loads`, which fails on fenced JSON. My wrapper strips fences.
- `test_schema_extractor.py` fails because `data/test.db` is committed and the table already
  exists. Other scripts use `D:\` paths and Mini-Dev rather than the dev set.
- GitHub's default branch is `member-3-schema-linking`, not `main`.

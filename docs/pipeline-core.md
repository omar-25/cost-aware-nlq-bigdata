# Pipeline Core

Run from the repository root with Python 3.11 or newer and install `requirements.txt`. The provider client uses `requests`. SQLite execution, prompt construction, and the test suite require no API keys. In Colab, check out the feature branch explicitly and keep the repository root as the working directory. Pass the path to a local or mounted BIRD SQLite file using `str` or `pathlib.Path`.

## Public interfaces

Import the following from `src.pipeline`.

| Interface | Behavior |
| --- | --- |
| `BirdExample.from_bird(record, database_path)` | Accepts a `BirdRecord` with `question_id`, `db_id`, `question`, and `SQL`. `evidence` may be absent, empty, or `None`. Returns a `BirdExample` with a `GenerationInput`, a `Path`, and evaluation-only `gold_sql`. |
| `load_schema(database_path, *, table_names=None)` | Returns a dictionary of `TableSchema` by table name. Each entry contains `ColumnSchema` objects with declared types and `ForeignKey` objects. `primary_key` gives the key columns in declaration order. Pass an iterable of exact table names to scope the result. An empty iterable returns an empty mapping and unknown names raise `ValueError`. A subset retains foreign keys to omitted tables. |
| `build_prompt(request, schema)` | Accepts `GenerationInput` and a schema mapping, and returns a plain-text request for one read-only SQLite query. The generation contract carries the question and evidence. Keep the BIRD `SQL` field in `BirdExample`, which is used for evaluation. |
| `execute_sql(database_path, sql, *, timeout_seconds=30.0)` | Returns an `ExecutionResult` with status, wall-clock latency in milliseconds, column labels, complete rows, and an error message on failure. Invalid timeout settings raise `ValueError`. |
| `compare_results(prediction, reference, *, order_sensitive=False, comparison_mode=None)` | Applies the comparison policy below to two `ExecutionResult` objects and returns a boolean. |
| `evaluate_prediction(example, predicted_sql, *, timeout_seconds=30.0, order_sensitive=False, comparison_mode=None)` | Runs both queries on the example's SQLite file with the same per-query timeout. Returns an `EvaluationResult` with the question and database IDs, both execution outcomes, a verdict, and `is_correct`. |

`ExecutionStatus` is `success`, `error`, or `timeout`. `EvaluationStatus` is `correct`, `incorrect`, `prediction_failed`, or `reference_failed`. A failed reference makes the example unscorable and takes precedence when both executions fail. Both execution errors remain available to the caller.

```python
from src.pipeline import BirdExample, build_prompt, evaluate_prediction, load_schema

example = BirdExample.from_bird(record, database_path)
schema = load_schema(example.database_path, table_names=selected_tables)
prompt = build_prompt(example.generation, schema)
result = evaluate_prediction(example, predicted_sql)
```

The caller supplies `record`, `database_path`, and `predicted_sql`. Pass `selected_tables=None` for the full schema or a table list from Member 3 when available. [The Condition A/B guide](pipeline-baselines.md) shows how to generate SQL with a provider client and run the full-schema experiments.

## Result comparison

- Both executions must succeed. Columns are compared by position and aliases are ignored.
- The default `multiset` mode ignores row order and preserves duplicate counts. The `ordered` mode compares row sequences. Both modes require equal column counts, including for empty results. `order_sensitive=True` selects ordered mode when no explicit `comparison_mode` is supplied.
- `comparison_mode="bird"` matches the official SQLite execution-accuracy comparison by comparing sets of row tuples. It ignores row ordering and duplicate counts. Two successful empty results match regardless of column count. [Official BIRD Dev execution evaluator](https://github.com/AlibabaResearch/DAMO-ConvAI/blob/main/bird/llm/src/evaluation.py)
- Values use Python's exact equality for SQLite return types. SQL `NULL` is represented as `None`, `1` equals `1.0`, and neither equals the text `"1"`. There is no numeric tolerance or text normalization.

Pipeline Core applies its read-only executor and timeout independently to each query and reports reference failures separately. These runtime rules also apply in BIRD mode.

## Runtime limits

- Connections open the specified SQLite file read-only. A SQLite authorizer allows query reads and blocks write statements, `ATTACH`, `PRAGMA` statements supplied by the caller, and extension loading. Python's single-statement `execute` rejects a second statement while accepting semicolons inside SQL strings.
- The timeout uses SQLite's progress handler during query execution and a busy timeout for database locks. It is cooperative, so blocking I/O or work inside an individual SQLite operation can delay interruption. Evaluation loads complete result sets into memory.
- Schema loading collects table metadata, including primary and foreign keys, and omits views. Neither the executor nor the prompt builder downloads data or connects to an LLM.

Run the synthetic SQLite test suite with `python -m unittest discover -s tests -v`.

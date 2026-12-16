# Draft: Results and Conclusions (Member 4)

> Every `[NUMBER FROM RUN]` must be filled from `results/figures/numbers.md`,
> which is generated from the JSONL files. Where the text offers alternatives
> in {braces}, keep the one the numbers support.
>
> **Status 16 Dec 2026:** only rows A and B are filled, from Member 2's real runs
> (`results/condition_a.jsonl`, `condition_b.jsonl`), on the 296 of their 299
> questions whose gold query ran within 30 s. C does not exist yet and D/E have
> not been run, so all other numbers are still open. If D/E cover the same 296
> questions the A/B values stay as they are; otherwise regenerate them.

## Results

### Setup

All five conditions were run on the same [NUMBER FROM RUN] questions from the
BIRD dev set, stratified by difficulty. Execution accuracy is the share of
questions whose query returns the same set of rows as the gold query. Dollar
costs are computed from the providers' published list prices, because the runs
themselves used free tiers. Every call is counted, including failed attempts.

### Cost versus accuracy

*Figure: `cost_vs_accuracy.png`*

| Condition | Accuracy (95% interval) | USD per 1,000 questions | Tokens per question | Calls per question | Median latency (s) |
| --- | --- | --- | --- | --- | --- |
| A: strong, full schema | 57.1% (51.4-62.6) | $0.48 | 1,142 | 1.01 | 0.99 |
| B: cheap, full schema | 57.8% (52.1-63.3) | $0.25 | 1,154 | 1.00 | 0.71 |
| C: cheap + linking | [NUMBER FROM RUN] | [NUMBER FROM RUN] | [NUMBER FROM RUN] | [NUMBER FROM RUN] | [NUMBER FROM RUN] |
| D: k cheap + voting | [NUMBER FROM RUN] | [NUMBER FROM RUN] | [NUMBER FROM RUN] | [NUMBER FROM RUN] | [NUMBER FROM RUN] |
| E: D + escalation | [NUMBER FROM RUN] | [NUMBER FROM RUN] | [NUMBER FROM RUN] | [NUMBER FROM RUN] | [NUMBER FROM RUN] |

Condition A sets the accuracy reference at 57.1% for
$0.48 per 1,000 questions, and B sets the cost floor at
$0.25 with 57.8% accuracy. The full pipeline, E,
reaches [NUMBER FROM RUN]%, a difference of [NUMBER FROM RUN] points from A, at
[NUMBER FROM RUN]% of A's cost. {E is cheaper than A. / E is not cheaper than
A: the calls spent on linking and voting cost more than they save.}

Where the intervals of two conditions overlap substantially, we do not claim
that one is more accurate than the other.

A and B used `openai/gpt-oss-120b` and `openai/gpt-oss-20b` on Groq. Their
latency includes retry waits, because Member 2's client times the whole request
including backoff.

### Does linking help? (C against B)

Linking changes accuracy from [NUMBER FROM RUN]% to [NUMBER FROM RUN]%. The
linking call costs $[NUMBER FROM RUN] per 1,000 questions, while the shorter
generation prompt saves $[NUMBER FROM RUN]. {The saving covers the call. / The
call costs more than it saves.}

### Does voting repair errors? (D against C)

Voting changes accuracy by [NUMBER FROM RUN] points and multiplies generation
cost by [NUMBER FROM RUN]. C uses one model, while D also draws on a second
model family, so this difference combines repeated sampling with model mixing.

### What does escalation buy? (E against D)

[NUMBER FROM RUN]% of questions had no clear majority and were escalated. This
raises accuracy by [NUMBER FROM RUN] points and adds $[NUMBER FROM RUN] per
1,000 questions. E reuses D's candidates, so the difference comes only from the
escalated questions.

### Where the money goes

*Figure: `phase_cost.png`*

In E, linking takes [NUMBER FROM RUN]% of the cost, generation
[NUMBER FROM RUN]% and escalation [NUMBER FROM RUN]%. Failed attempts account
for [NUMBER FROM RUN] calls per question. Their dollar cost is recorded as zero
because the providers return no token usage for them, so any amount billed for a
timed-out request is missing from the totals.

### Results by difficulty

*Figure: `difficulty_accuracy.png`*

On simple questions E reaches [NUMBER FROM RUN]% against [NUMBER FROM RUN]% for
A. On moderate questions the figures are [NUMBER FROM RUN]% and
[NUMBER FROM RUN]%, and on challenging ones [NUMBER FROM RUN]% and
[NUMBER FROM RUN]%. The challenging group has only [NUMBER FROM RUN] questions,
so its intervals are wide. The escalation rate {rises / does not rise} with
difficulty: [NUMBER FROM RUN]%, [NUMBER FROM RUN]% and [NUMBER FROM RUN]%.

## Conclusions

The project asked how much accuracy a text-to-SQL pipeline keeps as its cost
falls. On this subset, the full pipeline kept [NUMBER FROM RUN]% of the strong
model's accuracy at [NUMBER FROM RUN]% of its cost. {The cascade is worth using
at current list prices. / At current list prices, calling the strong model
directly is the better choice.}

### Limitations

- **Prices decide the outcome.** Costs use list prices read on 14 December 2026.
  The strong model's price is due to double on 1 January 2027, which would
  favour the pipeline. The logged token counts allow costs to be recomputed.
- **Voting cannot catch shared errors.** If the cheap models make the same
  mistake, the vote confirms it and the question is not escalated.
- **Matching rows is not proof of a correct query.** A wrong query can return
  the gold rows by coincidence, and some gold queries may contain errors.
- **The sampling thresholds were set by hand**, not tuned on separate data.
- **Scope.** The results cover one subset of one English benchmark on SQLite.

### Future work

Useful next steps are to learn the number of samples from linking features, to
escalate with the failed candidates as context, and to repeat the comparison
when prices change.

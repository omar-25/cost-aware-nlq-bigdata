# Draft: Results and Conclusions (Member 4)

> **Status 19 Dec 2026: filled.** All five conditions ran on the same 299
> questions; 296 are scored (see Setup). Every number below comes from the JSONL
> files: `results/figures/numbers.md` (`python -m src.orchestration.plots`) and
> `results/figures/paired.md` (`python -m experiments.paired_analysis`).

## Results

### Setup

All five conditions were run on the same 299 questions: the first 299 IDs of the
team's 500-question subset of the BIRD dev set (`experiments/completed_subset_ids.json`),
which are the questions Member 2's A and B runs completed. Three questions (575,
577 and 701) are excluded from every condition because their gold query timed
out at 30 s in at least one run, leaving 296: 195 simple, 77 moderate and 24
challenging. Execution accuracy is the share of questions whose query returns the
same set of rows as the gold query. Dollar costs are computed from the providers'
published list prices, because the runs themselves used free tiers. Every call is
counted, including failed attempts.

Accuracy intervals are 95% Wilson intervals. Because every condition answered the
same questions, pairs of conditions are also compared with an exact McNemar test,
which only counts the questions where exactly one of the two was right.

### Cost versus accuracy

*Figure: `cost_vs_accuracy.png`*

| Condition | Accuracy (95% interval) | USD per 1,000 questions | Tokens per question | Calls per question | Median latency (s) |
| --- | --- | --- | --- | --- | --- |
| A: strong, full schema | 57.1% (51.4-62.6) | $0.48 | 1,142 | 1.01 | 0.99 |
| B: cheap, full schema | 57.8% (52.1-63.3) | $0.25 | 1,154 | 1.00 | 0.71 |
| C: cheap + linking | 58.1% (52.4-63.6) | $0.33 | 1,236 | 2.07 | 2.14 |
| D: k cheap + voting | 61.1% (55.5-66.5) | $0.85 | 2,995 | 4.64 | 3.05 |
| E: D + escalation | 61.8% (56.2-67.2) | $0.91 | 3,138 | 4.76 | 3.20 |

Condition A sets the accuracy reference at 57.1% for $0.48 per 1,000 questions,
and B sets the cost floor at $0.25 with 57.8% accuracy. The full pipeline, E,
reaches 61.8%, 4.7 points above A, at 189% of A's cost. E is not cheaper than A:
the calls spent on linking and voting cost more than they save.

The reason is the price gap. On Groq the strong model costs only about twice as
much per question as the cheap one ($0.48 against $0.25 per 1,000), while D and E
make 4.6-4.8 calls per question. A cascade can only save money when the strong
model costs several times more than the cheap calls it replaces.

The accuracy intervals of all five conditions overlap. Paired on the same
questions, E was right on 23 questions where A was wrong and wrong on 9 where A was
right (exact McNemar p = 0.02). D against A gives 25 and 13 (p = 0.07), E against B
23 and 11 (p = 0.06), and D against B 24 and 14 (p = 0.14). Six comparisons were
made, so with a Bonferroni correction (p < 0.008) none of them is significant. We
read this as evidence that voting adds a few points of accuracy, not as proof.

A and B used `openai/gpt-oss-120b` and `openai/gpt-oss-20b` on Groq. Their
latency includes retry waits, because Member 2's client times the whole request
including backoff. D and E's 95th-percentile latency is 14.2 s, against 3.4 s for A.

### Does linking help? (C against B)

Linking changes accuracy from 57.8% to 58.1%: C and B disagree on 37 questions,
19 in C's favour and 18 in B's (p = 1.0), so there is no measurable effect. The
linking call costs $0.15 per 1,000 questions, while the shorter generation prompt
saves $0.07. The call costs more than it saves. Linking never failed: every
question got a usable table list.

The linker itself works well. Against the tables the gold SQL uses, it reaches
88.2% precision and 93.9% recall (micro; 91.9% and 94.4% averaged per question),
close to the 86.2% and 95.7% SchemaGraphSQL reports for the same graph method on
the full dev set. It kept every gold table for 265 of 296 questions (89.5%). On
those questions C and B are equally accurate (61.9% each), so a correct, smaller
schema did not help the cheap model. The likely reason is schema size: these
databases average 6.8 tables and the full-schema prompt is about 860 tokens, so
there is little irrelevant schema to remove. Of the 31 questions where linking
dropped a gold table, only one was caused by a missing foreign-key path; in the
rest the model did not name a needed table. These 31 are hard questions anyway:
B, with the full schema, solved only 7 of them (22.6%).

A linking prompt rewritten after SchemaGraphSQL (source and destination tables
defined by role, evidence in its own section, foreign keys listed) changed little
on the same 296 questions: recall 94.6% against 93.9%, every gold table kept for
90.9% against 89.5% (7 questions gained, 3 lost), F1 unchanged at 91.0%, at 37%
more linking input tokens (`results/figures/linking_prompt_test.md`). The prompt
is not what limits linking here.

### Does voting repair errors? (D against C)

Voting raises accuracy by 3.0 points (58.1% to 61.1%) and multiplies generation
cost by 3.8. The number of samples was 2 for 62 questions, 3 for 135 and 5 for 99.
C uses one model, while D also draws on a second model family, so this difference
combines repeated sampling with model mixing.

The vote is a useful confidence signal. When D had a clear majority (261
questions) its answer was right 66.7% of the time; when it did not (35 questions)
it was right only 20% of the time (7 of 35).

### What does escalation buy? (E against D)

11.8% of questions (35) had no clear majority and were escalated, all because the
candidates disagreed. This raises accuracy by 0.7 points and adds $0.06 per 1,000
questions. Escalation fixed 4 questions D had wrong and broke 2 that D had right.
E reuses D's candidates, so the difference comes only from the escalated questions.
Most weak-vote questions stayed wrong: the strong model, which is A's model, also
fails on most of the questions that split the cheap models.

### Where the money goes

*Figure: `phase_cost.png`*

In E, linking takes 16% of the cost, generation 77% and escalation 7%. Failed
attempts account for 0.18 calls per question. Their dollar cost is recorded as zero
because the providers return no token usage for them, so any amount billed for a
timed-out request is missing from the totals.

### Results by difficulty

*Figure: `difficulty_accuracy.png`*

On simple questions E reaches 72.8% against 67.2% for A. On moderate questions the
figures are 41.6% and 39.0%, and on challenging ones 37.5% and 33.3%. The
challenging group has only 24 questions, so its intervals are wide. The escalation
rate does not rise with difficulty: 11.3%, 13.0% and 12.5%.

## Conclusions

The project asked how much accuracy a text-to-SQL pipeline keeps as its cost
falls. On this subset, the full pipeline kept 108% of the strong model's accuracy
(61.8% against 57.1%) at 189% of its cost. At current list prices, calling the
strong model directly is the better choice on cost; the cascade is the better
choice only if a few points of accuracy are worth paying about twice as much.

The cheap model alone (B) matched the strong one at half the price, so on this
benchmark the cheapest condition is also among the best value. Voting, not
escalation, produced the accuracy gain, and the vote's agreement level reliably
flags answers that are likely wrong.

### Limitations

- **Prices decide the outcome.** Costs use list prices read on 14 December 2026
  (A's prices as set by Member 2). All runs used free tiers, so no money was
  spent. The logged token counts allow costs to be recomputed.
- **Voting cannot catch shared errors.** If the cheap models make the same
  mistake, the vote confirms it and the question is not escalated.
- **Matching rows is not proof of a correct query.** A wrong query can return
  the gold rows by coincidence, and some gold queries may contain errors.
- **The sampling thresholds were set by hand**, not tuned on separate data.
- **Gold timeouts depend on the machine.** 575 and 577 timed out at 30 s on Member
  2's Colab runs but not on ours; 701 timed out on both. All three are excluded
  from every condition.
- **The subset is the first 299 of 500 IDs**, the ones the A/B runs completed
  within the free tier, not a fresh random sample.
- **Scope.** The results cover one subset of one English benchmark on SQLite.

### Future work

Useful next steps are to learn the number of samples from linking features, to
escalate with the failed candidates as context, and to repeat the comparison
when prices change.

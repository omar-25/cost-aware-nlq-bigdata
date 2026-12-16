# Numbers for the report

Generated from the JSONL files by `plots.py`.

**Warning:** Conditions cover different questions (A: 299, B: 299, C: 38, D: 38, E: 38); comparing only the 38 they share.

## cost_vs_accuracy

| condition | questions | correct | accuracy | acc_low | acc_high | usd_per_question | usd_total | tokens_in_per_question | tokens_out_per_question | calls_per_question | latency_median_s | latency_p95_s | escalated_share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 38 | 11 | 0.2895 | 0.17 | 0.4476 | 0.000591 | 0.02246 | 943.2 | 393.9 | 1 | 1.173 | 2.844 | 0 |
| B | 38 | 12 | 0.3158 | 0.1908 | 0.4746 | 0.0003052 | 0.0116 | 943.2 | 402.2 | 1 | 0.6718 | 1.459 | 0 |
| C | 38 | 9 | 0.2368 | 0.1299 | 0.3921 | 0.0004137 | 0.01572 | 1168 | 398 | 2.026 | 3.175 | 7.393 | 0 |
| D | 38 | 10 | 0.2632 | 0.1497 | 0.4201 | 0.0011 | 0.0418 | 3010 | 907.4 | 4.737 | 5.669 | 18.35 | 0 |
| E | 38 | 11 | 0.2895 | 0.17 | 0.4476 | 0.001267 | 0.04814 | 3259 | 1027 | 5 | 6.184 | 15.89 | 0.2632 |

## phase_cost

| condition | phase | usd_per_question | tokens_per_question | calls_per_question |
| --- | --- | --- | --- | --- |
| A | linking | 0 | 0 | 0 |
| A | generation | 0.000591 | 1337 | 1 |
| A | retries | 0 | 0 | 0 |
| A | escalation | 0 | 0 | 0 |
| B | linking | 0 | 0 | 0 |
| B | generation | 0.0003052 | 1345 | 1 |
| B | retries | 0 | 0 | 0 |
| B | escalation | 0 | 0 | 0 |
| C | linking | 0.0001756 | 583.1 | 1 |
| C | generation | 0.0002381 | 982.6 | 1 |
| C | retries | 0 | 0 | 0.02632 |
| C | escalation | 0 | 0 | 0 |
| D | linking | 0.0001756 | 583.1 | 1 |
| D | generation | 0.0009245 | 3335 | 3.711 |
| D | retries | 0 | 0 | 0.02632 |
| D | escalation | 0 | 0 | 0 |
| E | linking | 0.0001756 | 583.1 | 1 |
| E | generation | 0.0009245 | 3335 | 3.711 |
| E | retries | 0 | 0 | 0.02632 |
| E | escalation | 0.0001668 | 368.2 | 0.2632 |

## difficulty_accuracy

| difficulty | condition | questions | correct | accuracy | acc_low | acc_high | usd_per_question | escalated_share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simple | A | 17 | 6 | 0.3529 | 0.1731 | 0.587 | 0.0005376 | 0 |
| simple | B | 17 | 7 | 0.4118 | 0.2161 | 0.6399 | 0.0002659 | 0 |
| simple | C | 17 | 5 | 0.2941 | 0.1328 | 0.5313 | 0.0003601 | 0 |
| simple | D | 17 | 6 | 0.3529 | 0.1731 | 0.587 | 0.0009119 | 0 |
| simple | E | 17 | 6 | 0.3529 | 0.1731 | 0.587 | 0.001083 | 0.2941 |
| moderate | A | 19 | 5 | 0.2632 | 0.1181 | 0.4879 | 0.0006062 | 0 |
| moderate | B | 19 | 5 | 0.2632 | 0.1181 | 0.4879 | 0.0003268 | 0 |
| moderate | C | 19 | 4 | 0.2105 | 0.08508 | 0.4333 | 0.0004419 | 0 |
| moderate | D | 19 | 4 | 0.2105 | 0.08508 | 0.4333 | 0.001215 | 0 |
| moderate | E | 19 | 5 | 0.2632 | 0.1181 | 0.4879 | 0.001345 | 0.2105 |
| challenging | A | 2 | 0 | 0 | 0 | 0.6576 | 0.0008995 | 0 |
| challenging | B | 2 | 0 | 0 | 0 | 0.6576 | 0.0004334 | 0 |
| challenging | C | 2 | 0 | 0 | 0 | 0.6576 | 0.000601 | 0 |
| challenging | D | 2 | 0 | 0 | 0 | 0.6576 | 0.001611 | 0 |
| challenging | E | 2 | 0 | 0 | 0 | 0.6576 | 0.002088 | 0.5 |

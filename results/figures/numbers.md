# Numbers for the report

Generated from the JSONL files by `plots.py`.

**Warning:** Gold SQL failed (timeout) in at least one condition for question(s) 575, 577, 701; excluded from every condition.

## cost_vs_accuracy

| condition | questions | correct | accuracy | acc_low | acc_high | usd_per_question | usd_total | tokens_in_per_question | tokens_out_per_question | calls_per_question | latency_median_s | latency_p95_s | escalated_share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | 296 | 169 | 0.5709 | 0.514 | 0.6261 | 0.0004827 | 0.1429 | 863.5 | 278.6 | 1.007 | 0.9867 | 3.379 | 0 |
| B | 296 | 171 | 0.5777 | 0.5208 | 0.6326 | 0.0002512 | 0.07436 | 863.5 | 290.1 | 1 | 0.7122 | 2.606 | 0 |
| C | 296 | 172 | 0.5811 | 0.5242 | 0.6359 | 0.0003339 | 0.09883 | 920.5 | 315.6 | 2.074 | 2.135 | 6.446 | 0 |
| D | 296 | 181 | 0.6115 | 0.5549 | 0.6652 | 0.0008467 | 0.2506 | 2254 | 740.8 | 4.642 | 3.049 | 14.19 | 0 |
| E | 296 | 183 | 0.6182 | 0.5617 | 0.6717 | 0.0009103 | 0.2694 | 2354 | 783.9 | 4.76 | 3.197 | 14.19 | 0.1182 |

## phase_cost

| condition | phase | usd_per_question | tokens_per_question | calls_per_question |
| --- | --- | --- | --- | --- |
| A | linking | 0 | 0 | 0 |
| A | generation | 0.0004827 | 1142 | 1 |
| A | retries | 0 | 0 | 0.006757 |
| A | escalation | 0 | 0 | 0 |
| B | linking | 0 | 0 | 0 |
| B | generation | 0.0002512 | 1154 | 1 |
| B | retries | 0 | 0 | 0 |
| B | escalation | 0 | 0 | 0 |
| C | linking | 0.0001484 | 470.5 | 1 |
| C | generation | 0.0001854 | 765.7 | 1 |
| C | retries | 0 | 0 | 0.07432 |
| C | escalation | 0 | 0 | 0 |
| D | linking | 0.0001484 | 470.5 | 1 |
| D | generation | 0.0006982 | 2524 | 3.459 |
| D | retries | 0 | 0 | 0.1824 |
| D | escalation | 0 | 0 | 0 |
| E | linking | 0.0001484 | 470.5 | 1 |
| E | generation | 0.0006982 | 2524 | 3.459 |
| E | retries | 0 | 0 | 0.1824 |
| E | escalation | 6.358e-05 | 143.1 | 0.1182 |

## difficulty_accuracy

| difficulty | condition | questions | correct | accuracy | acc_low | acc_high | usd_per_question | escalated_share |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| simple | A | 195 | 131 | 0.6718 | 0.6031 | 0.7338 | 0.0004536 | 0 |
| simple | B | 195 | 136 | 0.6974 | 0.6297 | 0.7576 | 0.0002338 | 0 |
| simple | C | 195 | 133 | 0.6821 | 0.6137 | 0.7434 | 0.0003076 | 0 |
| simple | D | 195 | 140 | 0.7179 | 0.651 | 0.7764 | 0.0007198 | 0 |
| simple | E | 195 | 142 | 0.7282 | 0.6618 | 0.7858 | 0.0007775 | 0.1128 |
| moderate | A | 77 | 30 | 0.3896 | 0.2884 | 0.5013 | 0.0005278 | 0 |
| moderate | B | 77 | 27 | 0.3506 | 0.2535 | 0.462 | 0.0002821 | 0 |
| moderate | C | 77 | 31 | 0.4026 | 0.3002 | 0.5142 | 0.0003846 | 0 |
| moderate | D | 77 | 32 | 0.4156 | 0.3121 | 0.5271 | 0.001067 | 0 |
| moderate | E | 77 | 32 | 0.4156 | 0.3121 | 0.5271 | 0.001134 | 0.1299 |
| challenging | A | 24 | 8 | 0.3333 | 0.1797 | 0.5329 | 0.0005752 | 0 |
| challenging | B | 24 | 8 | 0.3333 | 0.1797 | 0.5329 | 0.0002936 | 0 |
| challenging | C | 24 | 8 | 0.3333 | 0.1797 | 0.5329 | 0.0003847 | 0 |
| challenging | D | 24 | 9 | 0.375 | 0.2116 | 0.5729 | 0.001172 | 0 |
| challenging | E | 24 | 9 | 0.375 | 0.2116 | 0.5729 | 0.00127 | 0.125 |

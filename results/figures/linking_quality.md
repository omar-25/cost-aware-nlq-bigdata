# Schema-linking quality

Questions: 296. Gold tables come from the gold SQL (Member 3's `extract_gold_tables`).

| measure | value |
| --- | --- |
| precision, micro (pooled over all tables) | 88.2% |
| recall, micro | 93.9% |
| F1, micro | 91.0% |
| precision, macro (mean per question) | 91.9% |
| recall, macro | 94.4% |
| F1, macro | 93.1% |
| every gold table kept | 265/296 (89.5%) |
| exact table set | 225/296 (76.0%) |
| tables kept per question | 2.07 |
| gold tables per question | 1.94 |
| tables per database (mean over questions) | 6.81 |

## Questions where linking missed a gold table

- 31 questions; missing foreign-key path between the gold tables: 1
- by database: {'codebase_community': 9, 'card_games': 7, 'california_schools': 6, 'toxicology': 5, 'financial': 3, 'formula_1': 1}
- missed tables: {'frpm': 5, 'set_translations': 4, 'atom': 3, 'postHistory': 3, 'account': 2, 'connected': 2, 'bond': 2, 'sets': 2, 'posts': 2, 'users': 2}

## Accuracy by linking outcome

| linking | questions | B (full schema) | C (linked) | D (linked + vote) |
| --- | --- | --- | --- | --- |
| kept every gold table | 265 | 164/265 (61.9%) | 164/265 (61.9%) | 174/265 (65.7%) |
| missed a gold table | 31 | 7/31 (22.6%) | 8/31 (25.8%) | 7/31 (22.6%) |

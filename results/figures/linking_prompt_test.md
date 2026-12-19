# Linking prompt: Member 3's against the SchemaGraphSQL-style variant

Questions: 296. Same model (gemini-3.1-flash-lite), temperature 0, same path expansion.

| measure | Member 3's prompt | variant |
| --- | --- | --- |
| precision (micro) | 88.2% | 87.6% |
| recall (micro) | 93.9% | 94.6% |
| F1 (micro) | 91.0% | 91.0% |
| every gold table kept | 89.5% | 90.9% |
| exact table set | 76.0% | 74.7% |
| tables kept per question | 2.07 | 2.10 |
| linking input tokens per question | 446 | 613 |
| fallbacks to full schema | 0 | 0 |

Questions where the variant newly kept every gold table: 7; newly missed one: 3.

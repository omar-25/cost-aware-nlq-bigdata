# Cost-Aware Natural Language Queries for Big Data

This repository is the shared workspace for a project on cost-aware natural language querying of large datasets.

## Project structure

| Path | Purpose |
| --- | --- |
| `src/data_processing/` | Dataset preparation |
| `src/pipeline/` | Query pipeline |
| `src/schema_linking/` | Schema linking |
| `src/orchestration/` | Pipeline coordination |
| `notebooks/` | Google Colab and Jupyter notebooks |
| `experiments/` | Experiment scripts and configurations |
| `tests/` | Project tests |
| `data/` | Local datasets |
| `results/` | Local experiment outputs |
| `dashboard/` | Dashboard files |
| `docs/` | Project documentation |

## Google Colab setup

Open a Colab notebook and run this cell once per fresh runtime. Run subsequent cells from the repository root so paths such as `data/` and `results/` resolve consistently.

```python
!git clone --branch main https://github.com/omar-25/cost-aware-nlq-bigdata.git /content/cost-aware-nlq-bigdata
%cd /content/cost-aware-nlq-bigdata
%pip install -r requirements.txt
```

Upload datasets to `data/` or use mounted storage. Write generated experiment outputs under `results/` and copy anything you need to keep to persistent storage before the Colab runtime resets.

For local work, run `python -m pip install -r requirements.txt` from the repository root. Use `.env.example` as a template for local configuration and Colab Secrets for credentials needed in notebooks.

## Conditions D and E

See [docs/orchestration.md](docs/orchestration.md). The full run is `experiments/run_d_e.sh`.

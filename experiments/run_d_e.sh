#!/usr/bin/env bash
# Full run of conditions D and E, then the plots. Safe to repeat: it resumes.
# Extra arguments go to the runner, e.g.  experiments/run_d_e.sh --subset my_ids.json
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-.venv/bin/python}
"$PY" -m src.orchestration.warm_gold
"$PY" -m src.orchestration.run "$@"
"$PY" -m src.orchestration.plots

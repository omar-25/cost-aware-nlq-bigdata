# Member 1 dataset analysis and dashboard

This branch contains the Member 1 Colab notebook, its EDA tables and figures, the 500-question planned subset, and the Streamlit dashboard. The dashboard uses the A/B experiment logs and Member 4’s cost views from a separate integration checkout.

## Run the dashboard

1. Clone this branch and the integration branch into sibling folders.

   ```bash
   git clone --branch member1-dashboard --single-branch \
     https://github.com/omar-25/cost-aware-nlq-bigdata.git member1-dashboard

   git clone --branch member-4-integration --single-branch \
     https://github.com/omar-25/cost-aware-nlq-bigdata.git text-to-sql-integration
   ```

   If you already have either checkout, use its path in the commands below.

2. From the Member 1 checkout, create a Python environment and install the integration branch’s dependencies.

   ```bash
   cd member1-dashboard
   python3 -m venv ../text-to-sql-venv
   source ../text-to-sql-venv/bin/activate
   python -m pip install -r ../text-to-sql-integration/requirements.txt
   ```

3. Start Streamlit and open the local URL printed in the terminal.

   ```bash
   python -m streamlit run dashboard/baseline_dashboard.py -- \
     --integration-dir ../text-to-sql-integration
   ```

The integration checkout supplies `dashboard/cost_views.py`, `results/condition_a.jsonl`, and `results/condition_b.jsonl`. The dashboard reads those results locally and needs no API key.

## Results shown

The two baseline logs share 299 questions. The dashboard excludes three questions whose reference SQL timed out in at least one condition, leaving 296 comparable questions. For those runs, Condition A scored 169/296 (57.09%) and Condition B scored 171/296 (57.77%). The per-question view shows which queries succeeded, the generated SQL, and the estimated cost.

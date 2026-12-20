# Project Sentinel | Financial Operations & Risk Intelligence

## Learning notebook and production pathway

[Start here: context, theory, method selection and executed examples](notebooks/Project_Context_and_Methods.ipynb) · [Production readiness and release guide](docs/PRODUCTION_READINESS.md) · [Automated notebook checks](https://github.com/samuel6183/project-sentinel/actions/workflows/learning-notebook.yml)

Open the notebook in GitHub or run it in Jupyter from the repository root. For code-only verification: `python -m pip install -r requirements-learning.txt` then `python scripts/check_learning_notebook.py`. Existing research, application code and deployment settings are preserved. The new notebook tests do not certify live production.

![Focus](https://img.shields.io/badge/Focus-Payment%20Risk-17698a) ![Scope](https://img.shields.io/badge/Scope-Simulation%20Research-405c87) ![Stack](https://img.shields.io/badge/Stack-Python-0d766e)

## Sentinel Operations — operational pilot (v0.4)

Sentinel now has a separate, runnable investigation application that consolidates synthetic ledger, provider, support and employee adjustment events. It adds reconciliation signals, an authenticated risk queue, analyst/reviewer disposition, an audit trail and CSV export while retaining all original financial crime research.

**[Launch the public interactive demonstration](https://sentinel-operations-demo.enchantingmixer.chatgpt.site)** — fictional data and session-local case workflow; no real financial records or server-side production access.

Read-only Paystack and Zendesk sandbox snapshot adapters are now available. They are validated against mocked HTTP fixtures, not live test accounts. [Integration guide](docs/INTEGRATIONS.md).

**Monitored ingestion:** the private inbox runner validates full snapshots, retries transient failures, skips identical acknowledged files and logs accepted/rejected server attempts. [Pipeline operations guide](docs/PIPELINE_OPERATIONS.md).

**New private data ingestion:** upload CSV, Excel or structured PDF statements with column mapping and confirmation, or fetch new transactions from an authorized read-only PostgreSQL view. Run `python -m sentinel_ops --private` to keep test uploads separate from fictional data. [Data source setup and user manual](docs/DATA_SOURCES.md). PostgreSQL integration is designed for authorized normalized append-only test views; no employer database is connected.

**Run the local demo:**

```bash
pip install -r requirements-ops.txt
python -m sentinel_ops
```

Open http://127.0.0.1:8080 and sign in with a role-specific token printed in the terminal. The demo generates 263 fictional events and 62 signals across 120 references. The operational pipeline does not move money or establish fraud. Provider integrations require authorized sandbox credentials; production processing has not been validated. The public browser demonstration is deployed separately.

[Operations manual, architecture and security limits](docs/OPERATIONS.md) · [Operations CI](.github/workflows/operations.yml)

## Original research (preserved)

**Explore:** [Research paper](RESEARCH_PAPER.md) · [Model comparison](research/experiment_history.md) · [Run locally](#explore-and-reproduce)


**Independent simulation research · 31 distinct seeds · 3.1 million generated fictional attempts**

[Read the research paper](RESEARCH_PAPER.md) · [Full manuscript](research/Project_Sentinel_Research_Paper.txt) · [Explore Python notebook](notebooks/sentinel_analysis.ipynb) · [Citation](CITATION.cff)

## Abstract
A reproducible study of payment operations, reconciliation and cost-sensitive machine learning. Four sequential experiments compare Logistic Regression, Random Forest, XGBoost and Isolation Forest with chronological calibration, threshold selection and independent simulation replication.

## Key findings

| Experiment | Result |
|---|---|
| Operational baseline | 100,000 fictional attempts; 88.16% approved |
| Stage III: XGBoost minus Random Forest | −440.62 KES per 1,000; 95% CI [−585.90, −295.34] |
| Stage IV: XGBoost minus Logistic Regression | +216.00 KES per 1,000; 95% CI [26.16, 405.84] |
| Stage IV alternative label mechanism | −4.00 KES; 95% CI [−177.54, 169.54] |

![Paired contrasts](research/figures/paired_contrasts.svg)

![Cost comparison](research/figures/stage3_cost.svg)

The final original-mechanism comparison favors Logistic Regression on hypothetical cost, but recall remains low and the stress comparison is inconclusive. All data and costs are synthetic. No real fraud performance or realized savings are established.

## Explore and reproduce

[Experiment history and detailed results](research/experiment_history.md) · [V4 protocol](docs/confirmation_protocol.md) · [Successful V4 workflow](https://github.com/samuel6183/project-sentinel/actions/runs/45854541752)

```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m sentinel.pipeline --rows 100000 --seed 42
streamlit run app.py
```

Public dashboard hosting is not confirmed. The online paper integrates the principal findings and plots; the original complete manuscript and protocols preserve the full research. Charts use reported simulation outcomes, not new execution. Independent working paper, not peer reviewed.

[Research portfolio](https://github.com/samuel6183)

## Verification status

[![Sentinel tests](https://github.com/samuel6183/project-sentinel/actions/workflows/test.yml/badge.svg)](https://github.com/samuel6183/project-sentinel/actions/workflows/test.yml)

[Latest successful validation inspected on 28 November 2026](https://github.com/samuel6183/project-sentinel/actions/runs/45922729501). This is evidence of automated workflow execution, not independent scientific replication or a verified public deployment.

# ACME Horizon — Enterprise Data Quality Framework

An enterprise-grade data quality validation, scoring, and audit framework for
**ACME Horizon**'s global revenue data lake.

The framework ingests audit extracts from heterogeneous source systems
(Salesforce, HubSpot, Snowflake, BigQuery, Databricks), runs a configurable
chain of validators, scores every record on a composite 0–100 scale, and
exposes the results through an interactive Streamlit dashboard plus three
exportable CSV reports.

---

## Project Overview

ACME Horizon's analytics teams ingest revenue, contract, and customer-health
data from five upstream systems into a multi-stage data lake. As volume
grew, downstream consumers began encountering schema drift, duplicate
customer rows, stale ingestion windows, and out-of-range scores. This
framework provides a **single, opinionated quality control plane** that:

- Detects validation failures *before* they hit curated data marts.
- Quantifies dataset health so SLAs can be enforced per source system.
- Surfaces failing records to data stewards through an audit-style UI.
- Produces auditor-ready CSV reports for monthly governance reviews.

---

## Validation Architecture

The pipeline is a deterministic four-stage chain. Each stage **annotates**
the DataFrame rather than dropping rows, so downstream stages can reason
about everything that came before.

```
                ┌──────────────┐
   raw CSV ──▶  │ load_audit_  │
                │   dataset    │
                └──────┬───────┘
                       ▼
   ┌────────────────────────────────────────┐
   │ 1. SchemaValidator                     │
   │    • required columns / fields         │
   │    • allowed payment & contract values │
   │    • score range (0..100)              │
   │    • non-negative invoice amount       │
   │    • upstream schema_mismatch_flag     │
   └────────────────┬───────────────────────┘
                    ▼
   ┌────────────────────────────────────────┐
   │ 2. DuplicateChecker                    │
   │    • hard duplicates on record_id      │
   │    • customer + product duplicates     │
   │    • upstream duplicate_flag           │
   └────────────────┬───────────────────────┘
                    ▼
   ┌────────────────────────────────────────┐
   │ 3. AnomalyDetector                     │
   │    • IQR invoice amount outliers       │
   │    • stale ingestion timestamps        │
   │    • invalid scores (NaN / out-range)  │
   │    • unknown payment / contract states │
   └────────────────┬───────────────────────┘
                    ▼
   ┌────────────────────────────────────────┐
   │ 4. QualityScorer                       │
   │    • composite record_quality_score    │
   │    • failure_severity bucket           │
   │    • dataset health KPIs               │
   └────────────────┬───────────────────────┘
                    ▼
              Streamlit UI · CSV exports
```

The orchestrator lives in `utils/data_loader.py::run_full_validation`.

---

## Rules Engine Explanation

### 1. Schema Rules (`validators/schema_validator.py`)

| Rule | Field(s) | Behaviour |
|---|---|---|
| Required fields populated | `record_id`, `source_system`, `customer_id`, `transaction_date`, `ingestion_timestamp`, `invoice_amount_eur` | Row fails if any are null. |
| Allowed payment status | `payment_status` | Must be one of `Paid`, `Pending`, `Overdue`, `Refunded`. |
| Allowed contract status | `contract_status` | Must be one of `Active`, `Renewed`, `Pending Renewal`, `Terminated`. |
| Score range | `customer_health_score`, `churn_risk_score`, `data_quality_score` | Must be within `[0, 100]`. |
| Non-negative invoice | `invoice_amount_eur` | `>= 0` when present. |
| Upstream mismatch flag | `schema_mismatch_flag` | Honoured if `Y`. |

### 2. Duplicate Rules (`validators/duplicate_checker.py`)

- **Hard duplicate** — same `record_id` appearing more than once.
- **Customer duplicate** — same `customer_id` + `product_name` occurring
  multiple times in the snapshot.
- **Upstream flag** — preserves rows already marked `duplicate_flag = 'Y'`.

### 3. Anomaly Rules (`validators/anomaly_detector.py`)

- **Invoice outliers** — IQR rule with a configurable multiplier (default 1.5).
- **Stale timestamps** — `ingestion_timestamp` older than `freshness_days`
  (default 30) from the most recent ingestion.
- **Invalid scores** — NaN or values outside `[0, 100]`.
- **Unknown states** — payment / contract values outside the contract.

### 4. Quality Scoring (`validators/quality_scoring.py`)

The composite **record quality score** is a weighted blend (defaults shown):

| Component | Weight | Source |
|---|---|---|
| Upstream `data_quality_score` | 0.45 | Pipeline-reported score |
| Schema validity | 0.20 | `schema_valid` flag |
| Duplicate-free | 0.15 | `is_duplicate_any` flag (inverted) |
| No missing fields | 0.10 | `100 - missing_fields_count × 25` |
| Anomaly-free | 0.10 | `is_anomaly` flag (inverted) |

Weights are re-normalised, so any subset can be re-tuned without code changes.

**Failure severity** is then derived from the validation issue type and the
resulting record score:

- `Critical` — schema mismatch, null transaction date, negative invoice, or score < 40
- `High`     — invalid churn / health score, stale timestamp, or score < 60
- `Medium`   — missing invoice, inconsistent contract, duplicate, or score < 75
- `Low`      — invalid payment status or any remaining warning
- `None`     — passed cleanly

---

## Tech Stack

- **Python 3.10+**
- **Pandas** — vectorised validation logic and aggregations
- **Streamlit** — interactive enterprise audit dashboard
- **Plotly** — pie / bar / histogram / area visualisations

No external services or databases are required; everything runs on top of
the CSV in `data/`.

---

## Project Structure

```
acme-data-quality-framework/
├── data/
│   └── enterprise_data_quality_audit.csv
├── reports/                      # validation_summary, failed_records, quality_score_report
├── validators/
│   ├── __init__.py
│   ├── schema_validator.py
│   ├── duplicate_checker.py
│   ├── quality_scoring.py
│   └── anomaly_detector.py
├── utils/
│   ├── __init__.py
│   ├── data_loader.py
│   ├── reporting.py
│   └── metrics.py
├── app.py                        # Streamlit entry point
├── requirements.txt
└── README.md
```

---

## Setup Instructions

### 1. Clone and enter the project

```bash
git clone https://github.com/<your-org>/acme-data-quality-framework.git
cd acme-data-quality-framework
```

### 2. Create a virtual environment (recommended)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Run the dashboard

```bash
streamlit run app.py
```

The dashboard will open at `http://localhost:8501`.

### 5. Generate reports from the command line (optional)

```bash
python -c "from utils import run_full_validation, export_all_reports; \
           df = run_full_validation(); \
           print(export_all_reports(df))"
```

The three CSV reports are written to the `reports/` folder:

- `validation_summary.csv` — KPI roll-up by source system + department
- `failed_records.csv` — every failed/warning row with consolidated reason
- `quality_score_report.csv` — record-level scores and failure severities

---

## Dashboard Features

### Top Metrics
- Total Records
- Passed Validations
- Failed Validations
- Warnings
- Average Quality Score

### Charts
- Validation Status Distribution (donut)
- Quality Score Histogram
- Source System Failure Rates
- Missing Fields Trend
- Duplicate Records by Department
- Failure Severity Mix

### Tables
- Failed Validation Records (with consolidated failure reasons)
- Duplicate Customers
- Schema Mismatch Events
- Validation Summary by source system + department

### Filters
- Department
- Country
- Source System
- Validation Status

---

## Screenshots

> Drop dashboard screenshots into a `screenshots/` folder and reference them
> here once captured.

```
screenshots/
├── 01-overview.png        # Top KPI strip + status distribution
├── 02-quality-charts.png  # Histogram & source failure rates
├── 03-audit-tables.png    # Failed records & duplicates tabs
└── 04-severity-mix.png    # Failure severity bar chart
```

Example markdown:

```markdown
![Overview](screenshots/01-overview.png)
![Quality charts](screenshots/02-quality-charts.png)
![Audit tables](screenshots/03-audit-tables.png)
![Severity mix](screenshots/04-severity-mix.png)
```

---

## Extending the Framework

- **Add a new rule** — create a method in the relevant validator class and
  surface its annotation column in `data_loader.run_full_validation`.
- **Tune scoring weights** — edit `SCORING_WEIGHTS` in
  `validators/quality_scoring.py`. Weights are re-normalised automatically.
- **Plug in a new source** — drop the CSV into `data/` and pass the path to
  `load_audit_dataset(path=...)`.

---

## License

Internal use within ACME Horizon. Adapt freely for your own data quality
audit programme.

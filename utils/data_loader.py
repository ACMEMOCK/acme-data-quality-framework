"""
Data Loader & Pipeline Orchestrator
===================================

Loads the enterprise audit CSV and runs the full chain of validators in the
canonical order:

    raw  →  schema  →  duplicate  →  anomaly  →  scoring

The module exposes both a thin loader (`load_audit_dataset`) and an
end-to-end orchestrator (`run_full_validation`) used by the Streamlit
dashboard and any batch jobs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

from validators.anomaly_detector import AnomalyDetector
from validators.duplicate_checker import DuplicateChecker
from validators.quality_scoring import QualityScorer
from validators.schema_validator import SchemaValidator


DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "enterprise_data_quality_audit.csv"

DATE_COLUMNS = ["transaction_date", "ingestion_timestamp"]


def load_audit_dataset(path: Optional[Path | str] = None) -> pd.DataFrame:
    """Load the audit CSV and parse known datetime columns."""
    csv_path = Path(path) if path else DEFAULT_DATA_PATH
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Audit dataset not found at {csv_path}. "
            "Place enterprise_data_quality_audit.csv inside the data/ folder."
        )

    df = pd.read_csv(csv_path)

    if "transaction_date" in df.columns:
        df["transaction_date"] = pd.to_datetime(df["transaction_date"], errors="coerce")
    if "ingestion_timestamp" in df.columns:
        df["ingestion_timestamp"] = pd.to_datetime(
            df["ingestion_timestamp"], errors="coerce", utc=True
        )

    for flag in ("duplicate_flag", "schema_mismatch_flag"):
        if flag in df.columns:
            df[flag] = df[flag].astype(str).str.upper().fillna("N")

    if "validation_issue" in df.columns:
        df["validation_issue"] = df["validation_issue"].fillna("")

    return df


def run_full_validation(
    df: Optional[pd.DataFrame] = None,
    path: Optional[Path | str] = None,
    freshness_days: int = 30,
) -> pd.DataFrame:
    """
    Execute the validation pipeline end-to-end and return the enriched
    DataFrame ready for dashboards & exports.

    Adds these columns (besides the original ones):
        schema_valid, schema_issues, payment_status_valid, ...
        is_hard_duplicate, is_customer_duplicate, is_duplicate_any
        anomaly_*  (per-rule), is_anomaly, anomaly_reason
        record_quality_score, failure_severity
    """
    if df is None:
        df = load_audit_dataset(path)

    schema = SchemaValidator()
    dup = DuplicateChecker()
    anom = AnomalyDetector(freshness_days=freshness_days)
    scorer = QualityScorer()

    enriched = schema.validate(df)
    enriched = dup.annotate(enriched)
    enriched = anom.detect(enriched)
    enriched = scorer.score_dataframe(enriched)

    return enriched

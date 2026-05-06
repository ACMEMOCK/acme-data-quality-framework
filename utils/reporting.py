"""
Reporting Module
================

Builds the three core export reports and provides a single helper to write
all of them to the `reports/` folder:

* ``validation_summary.csv``     — KPI roll-up by source system.
* ``failed_records.csv``         — every row that failed/warned, with reasons.
* ``quality_score_report.csv``   — record-level scores + severities.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

import pandas as pd

DEFAULT_REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports"


def build_validation_summary(df: pd.DataFrame) -> pd.DataFrame:
    """KPI roll-up grouped by source system + department."""
    if df.empty:
        return pd.DataFrame(
            columns=[
                "source_system",
                "department",
                "total_records",
                "passed",
                "failed",
                "warning",
                "avg_quality_score",
                "failure_rate_pct",
            ]
        )

    grouped = df.groupby(["source_system", "department"], dropna=False)
    summary = grouped.agg(
        total_records=("record_id", "count"),
        passed=("validation_status", lambda s: int((s == "Passed").sum())),
        failed=("validation_status", lambda s: int((s == "Failed").sum())),
        warning=("validation_status", lambda s: int((s == "Warning").sum())),
        avg_quality_score=("data_quality_score", "mean"),
    ).reset_index()
    summary["failure_rate_pct"] = (
        (summary["failed"] + summary["warning"])
        / summary["total_records"]
        * 100
    ).round(2)
    summary["avg_quality_score"] = summary["avg_quality_score"].round(2)
    return summary.sort_values(
        ["failure_rate_pct", "total_records"], ascending=[False, False]
    )


def build_failed_records_report(df: pd.DataFrame) -> pd.DataFrame:
    """Every row with status != Passed, with consolidated reason."""
    if df.empty:
        return df.head(0)

    bad = df[df["validation_status"].isin(["Failed", "Warning"])].copy()

    def _reason(row: pd.Series) -> str:
        parts = []
        if row.get("validation_issue"):
            parts.append(str(row["validation_issue"]))
        schema_issues = row.get("schema_issues")
        if isinstance(schema_issues, list) and schema_issues:
            parts.extend(schema_issues)
        anomaly = row.get("anomaly_reason")
        if isinstance(anomaly, str) and anomaly:
            parts.append(anomaly)
        return "; ".join(dict.fromkeys(p for p in parts if p))

    bad["consolidated_reason"] = bad.apply(_reason, axis=1)

    keep_cols = [
        "record_id",
        "source_system",
        "business_unit",
        "department",
        "country",
        "customer_id",
        "customer_name",
        "product_name",
        "validation_status",
        "validation_issue",
        "consolidated_reason",
        "failure_severity",
        "data_quality_score",
        "record_quality_score",
        "missing_fields_count",
        "duplicate_flag",
        "schema_mismatch_flag",
        "pipeline_stage",
        "ingestion_timestamp",
    ]
    keep_cols = [c for c in keep_cols if c in bad.columns]
    return bad[keep_cols].sort_values(
        ["failure_severity", "record_quality_score"], ascending=[True, True]
    )


def build_quality_score_report(df: pd.DataFrame) -> pd.DataFrame:
    """Record-level quality + severity report."""
    if df.empty:
        return df.head(0)

    cols = [
        "record_id",
        "source_system",
        "department",
        "country",
        "customer_id",
        "customer_name",
        "data_quality_score",
        "record_quality_score",
        "validation_status",
        "failure_severity",
        "missing_fields_count",
        "is_duplicate_any",
        "is_anomaly",
        "schema_valid",
    ]
    cols = [c for c in cols if c in df.columns]
    out = df[cols].copy()
    return out.sort_values("record_quality_score", ascending=True)


def export_all_reports(
    df: pd.DataFrame, output_dir: Optional[Path | str] = None
) -> Dict[str, Path]:
    """
    Write the three CSV reports to ``output_dir`` (defaults to repo `reports/`).
    Returns a mapping of report name → file path.
    """
    out_dir = Path(output_dir) if output_dir else DEFAULT_REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    paths = {
        "validation_summary": out_dir / "validation_summary.csv",
        "failed_records": out_dir / "failed_records.csv",
        "quality_score_report": out_dir / "quality_score_report.csv",
    }

    build_validation_summary(df).to_csv(paths["validation_summary"], index=False)
    build_failed_records_report(df).to_csv(paths["failed_records"], index=False)
    build_quality_score_report(df).to_csv(paths["quality_score_report"], index=False)

    return paths

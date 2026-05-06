"""
Aggregation helpers used by the dashboard.
"""

from __future__ import annotations

from typing import Dict

import pandas as pd


def compute_top_metrics(df: pd.DataFrame) -> Dict[str, float | int]:
    """
    Top-of-dashboard KPIs:
        total_records, passed_validations, failed_validations,
        warning_validations, avg_quality_score, dataset_health_pct.
    """
    if df.empty:
        return {
            "total_records": 0,
            "passed_validations": 0,
            "failed_validations": 0,
            "warning_validations": 0,
            "avg_quality_score": 0.0,
            "dataset_health_pct": 0.0,
        }

    counts = df["validation_status"].value_counts()
    passed = int(counts.get("Passed", 0))
    failed = int(counts.get("Failed", 0))
    warning = int(counts.get("Warning", 0))
    total = len(df)

    return {
        "total_records": total,
        "passed_validations": passed,
        "failed_validations": failed,
        "warning_validations": warning,
        "avg_quality_score": round(float(df["data_quality_score"].mean()), 2),
        "dataset_health_pct": round(passed / total * 100, 2) if total else 0.0,
    }


def source_failure_rates(df: pd.DataFrame) -> pd.DataFrame:
    """
    Failure rate per source system.
    A row is "failed" if validation_status is Failed *or* Warning.
    """
    if df.empty or "source_system" not in df.columns:
        return pd.DataFrame(
            columns=[
                "source_system",
                "total_records",
                "failed_records",
                "failure_rate_pct",
            ]
        )

    grouped = df.groupby("source_system")
    summary = grouped.agg(
        total_records=("record_id", "count"),
        failed_records=(
            "validation_status",
            lambda s: int((s.isin(["Failed", "Warning"])).sum()),
        ),
    ).reset_index()
    summary["failure_rate_pct"] = (
        summary["failed_records"] / summary["total_records"] * 100
    ).round(2)
    return summary.sort_values("failure_rate_pct", ascending=False)


def missing_fields_trend(df: pd.DataFrame) -> pd.DataFrame:
    """
    Trend of missing fields over ingestion date (daily granularity).
    """
    if df.empty or "ingestion_timestamp" not in df.columns:
        return pd.DataFrame(columns=["ingestion_date", "missing_fields"])

    work = df.copy()
    work["ingestion_date"] = pd.to_datetime(
        work["ingestion_timestamp"], errors="coerce", utc=True
    ).dt.date
    trend = (
        work.groupby("ingestion_date", dropna=True)["missing_fields_count"]
        .sum()
        .reset_index(name="missing_fields")
        .sort_values("ingestion_date")
    )
    return trend


def quality_score_distribution(df: pd.DataFrame) -> pd.Series:
    """Histogram-friendly score series."""
    if df.empty:
        return pd.Series([], dtype=float)
    col = "record_quality_score" if "record_quality_score" in df.columns else "data_quality_score"
    return df[col].dropna()


def status_distribution(df: pd.DataFrame) -> pd.DataFrame:
    """Count per validation_status."""
    if df.empty:
        return pd.DataFrame(columns=["validation_status", "count"])
    counts = df["validation_status"].value_counts()
    return pd.DataFrame(
        {"validation_status": counts.index, "count": counts.values}
    )

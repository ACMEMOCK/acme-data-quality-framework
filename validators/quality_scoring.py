"""
Quality Scoring System
======================

Produces three layers of quality intelligence:

1. **Record-level Quality Score** — composite 0–100 score combining the
   upstream `data_quality_score` with framework-derived signals (schema,
   duplicates, missing fields, anomalies).

2. **Dataset Health %** — share of rows that pass every validator.

3. **Failure Severity** — Critical / High / Medium / Low / None, mapped from
   the type of validation issue and the resulting record score.

The component weights live in :data:`SCORING_WEIGHTS` and can be swapped out
for environment-specific tuning without code changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

import pandas as pd


SCORING_WEIGHTS: Dict[str, float] = {
    "upstream_score": 0.45,
    "schema_valid": 0.20,
    "no_duplicate": 0.15,
    "no_missing": 0.10,
    "no_anomaly": 0.10,
}

CRITICAL_ISSUES = {"Schema mismatch", "Negative invoice amount", "Null transaction date"}
HIGH_ISSUES = {"Invalid churn score", "Out-of-range health score", "Stale ingestion timestamp"}
MEDIUM_ISSUES = {"Missing invoice amount", "Inconsistent contract status", "Duplicate customer record"}
LOW_ISSUES = {"Invalid payment status"}


@dataclass
class QualityScorer:
    """Computes composite record scores and dataset-level health metrics."""

    weights: Dict[str, float] = field(default_factory=lambda: SCORING_WEIGHTS.copy())

    def _normalise_weights(self) -> Dict[str, float]:
        total = sum(self.weights.values()) or 1.0
        return {k: v / total for k, v in self.weights.items()}

    def score_record(self, row: pd.Series) -> float:
        """Return a composite 0..100 score for a single record."""
        w = self._normalise_weights()

        upstream = float(row.get("data_quality_score", 0) or 0)
        schema_ok = 100.0 if bool(row.get("schema_valid", True)) else 0.0
        no_dup = 0.0 if bool(row.get("is_duplicate_any", False)) else 100.0
        missing = float(row.get("missing_fields_count", 0) or 0)
        no_missing = max(0.0, 100.0 - missing * 25.0)
        no_anomaly = 0.0 if bool(row.get("is_anomaly", False)) else 100.0

        composite = (
            w["upstream_score"] * upstream
            + w["schema_valid"] * schema_ok
            + w["no_duplicate"] * no_dup
            + w["no_missing"] * no_missing
            + w["no_anomaly"] * no_anomaly
        )
        return round(min(100.0, max(0.0, composite)), 2)

    @staticmethod
    def severity(row: pd.Series) -> str:
        """Translate the validation_issue + score into a severity bucket."""
        status = str(row.get("validation_status", "")).strip()
        issue = str(row.get("validation_issue", "") or "").strip()
        score = float(row.get("record_quality_score", row.get("data_quality_score", 100)))

        if status == "Passed" and not issue:
            return "None"
        if issue in CRITICAL_ISSUES or score < 40:
            return "Critical"
        if issue in HIGH_ISSUES or score < 60:
            return "High"
        if issue in MEDIUM_ISSUES or score < 75 or status == "Failed":
            return "Medium"
        if issue in LOW_ISSUES or status == "Warning":
            return "Low"
        return "Low"

    def score_dataframe(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add `record_quality_score` and `failure_severity` columns."""
        out = df.copy()
        out["record_quality_score"] = out.apply(self.score_record, axis=1)
        out["failure_severity"] = out.apply(self.severity, axis=1)
        return out

    def dataset_health(self, df: pd.DataFrame) -> Dict[str, float]:
        """Aggregate dataset-level KPIs."""
        if df.empty:
            return {
                "total_records": 0,
                "passed_records": 0,
                "failed_records": 0,
                "warning_records": 0,
                "health_percentage": 0.0,
                "average_quality_score": 0.0,
                "average_record_score": 0.0,
            }
        status_counts = df["validation_status"].value_counts()
        passed = int(status_counts.get("Passed", 0))
        failed = int(status_counts.get("Failed", 0))
        warning = int(status_counts.get("Warning", 0))
        total = len(df)
        return {
            "total_records": total,
            "passed_records": passed,
            "failed_records": failed,
            "warning_records": warning,
            "health_percentage": round(passed / total * 100, 2),
            "average_quality_score": round(float(df["data_quality_score"].mean()), 2),
            "average_record_score": round(
                float(df.get("record_quality_score", df["data_quality_score"]).mean()), 2
            ),
        }

    def severity_breakdown(self, df: pd.DataFrame) -> pd.DataFrame:
        if "failure_severity" not in df.columns:
            df = self.score_dataframe(df)
        order: List[str] = ["Critical", "High", "Medium", "Low", "None"]
        counts = df["failure_severity"].value_counts().reindex(order, fill_value=0)
        out = pd.DataFrame({"severity": counts.index, "count": counts.values})
        return out


def score_records(df: pd.DataFrame) -> pd.DataFrame:
    """Convenience wrapper that returns the scored DataFrame."""
    return QualityScorer().score_dataframe(df)

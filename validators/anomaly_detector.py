"""
Anomaly Detector
================

Statistical and rule-based anomaly detection for the audit dataset:

* **Invoice amount outliers**         — IQR-based (1.5 × IQR rule).
* **Stale ingestion timestamps**      — older than `freshness_days` from the
  most recent ingestion or from "now".
* **Score anomalies**                  — health/churn scores outside [0, 100].
* **Suspicious payment / contract states** — values outside the contract.

Returns a row-wise annotation so the dashboard can highlight anomalies
without dropping context.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict

import pandas as pd

from .schema_validator import ALLOWED_PAYMENT_STATUS, ALLOWED_CONTRACT_STATUS


@dataclass
class AnomalyDetector:
    """Detects record-level anomalies and freshness violations."""

    freshness_days: int = 30
    iqr_multiplier: float = 1.5

    def _invoice_outliers(self, df: pd.DataFrame) -> pd.Series:
        amounts = pd.to_numeric(df["invoice_amount_eur"], errors="coerce")
        q1, q3 = amounts.quantile([0.25, 0.75])
        iqr = q3 - q1
        if iqr == 0 or pd.isna(iqr):
            return pd.Series(False, index=df.index)
        lower = q1 - self.iqr_multiplier * iqr
        upper = q3 + self.iqr_multiplier * iqr
        return (amounts < lower) | (amounts > upper)

    def _stale_timestamps(self, df: pd.DataFrame) -> pd.Series:
        ts = pd.to_datetime(df["ingestion_timestamp"], errors="coerce", utc=True)
        if ts.notna().sum() == 0:
            return pd.Series(False, index=df.index)
        reference = ts.max()
        cutoff = reference - pd.Timedelta(days=self.freshness_days)
        return ts < cutoff

    def _invalid_scores(self, df: pd.DataFrame) -> pd.Series:
        cols = ["customer_health_score", "churn_risk_score", "data_quality_score"]
        out = pd.Series(False, index=df.index)
        for col in cols:
            if col in df.columns:
                vals = pd.to_numeric(df[col], errors="coerce")
                out |= (vals < 0) | (vals > 100) | vals.isna()
        return out

    def _invalid_states(self, df: pd.DataFrame) -> pd.Series:
        bad_payment = ~df["payment_status"].isin(ALLOWED_PAYMENT_STATUS)
        bad_contract = ~df["contract_status"].isin(ALLOWED_CONTRACT_STATUS)
        return bad_payment | bad_contract

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        """Return df + per-row anomaly columns."""
        out = df.copy()
        out["anomaly_invoice_outlier"] = self._invoice_outliers(out)
        out["anomaly_stale_timestamp"] = self._stale_timestamps(out)
        out["anomaly_invalid_score"] = self._invalid_scores(out)
        out["anomaly_invalid_state"] = self._invalid_states(out)
        out["is_anomaly"] = out[
            [
                "anomaly_invoice_outlier",
                "anomaly_stale_timestamp",
                "anomaly_invalid_score",
                "anomaly_invalid_state",
            ]
        ].any(axis=1)

        def _reason(row: pd.Series) -> str:
            reasons = []
            if row["anomaly_invoice_outlier"]:
                reasons.append("Invoice amount outlier")
            if row["anomaly_stale_timestamp"]:
                reasons.append("Stale ingestion timestamp")
            if row["anomaly_invalid_score"]:
                reasons.append("Invalid score range")
            if row["anomaly_invalid_state"]:
                reasons.append("Unknown payment/contract state")
            return "; ".join(reasons)

        out["anomaly_reason"] = out.apply(_reason, axis=1)
        return out

    def freshness_report(self, df: pd.DataFrame) -> Dict[str, object]:
        ts = pd.to_datetime(df["ingestion_timestamp"], errors="coerce", utc=True)
        if ts.notna().sum() == 0:
            return {"latest": None, "earliest": None, "stale_count": 0}
        stale = self._stale_timestamps(df).sum()
        return {
            "latest": ts.max().isoformat() if pd.notna(ts.max()) else None,
            "earliest": ts.min().isoformat() if pd.notna(ts.min()) else None,
            "stale_count": int(stale),
            "freshness_days": self.freshness_days,
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
        }


def detect_anomalies(df: pd.DataFrame, freshness_days: int = 30) -> pd.DataFrame:
    """Convenience wrapper."""
    return AnomalyDetector(freshness_days=freshness_days).detect(df)

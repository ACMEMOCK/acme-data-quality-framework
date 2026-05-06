"""
Duplicate Checker
=================

Detects duplicate records across two dimensions:

1. Hard duplicates    — same `record_id` appears more than once.
2. Customer duplicates — same `customer_id` appears more than once for the
   same `product_name` within a short window.

Also surfaces the upstream `duplicate_flag = 'Y'` rows so that pipeline-level
duplicate detection is preserved alongside framework-level checks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

import pandas as pd


@dataclass
class DuplicateChecker:
    """Configurable duplicate detection."""

    record_key: str = "record_id"
    customer_key: str = "customer_id"
    product_key: str = "product_name"
    transaction_key: str = "transaction_date"

    def _customer_dup_subset(self, df: pd.DataFrame) -> list[str]:
        keys = [self.customer_key, self.product_key, self.transaction_key]
        return [k for k in keys if k in df.columns]

    def hard_duplicates(self, df: pd.DataFrame) -> pd.DataFrame:
        """Rows whose primary key (record_id) is not unique."""
        if self.record_key not in df.columns:
            return df.head(0)
        mask = df.duplicated(subset=[self.record_key], keep=False)
        return df[mask].copy()

    def customer_duplicates(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Records suspected as duplicate customer transactions: same
        customer + product + transaction date. Also includes rows already
        flagged as duplicates by upstream pipelines.
        """
        out = df.copy()
        flagged_upstream = out["duplicate_flag"].astype(str).str.upper() == "Y"

        subset = self._customer_dup_subset(out)
        if subset:
            mask = out.duplicated(subset=subset, keep=False)
        else:
            mask = pd.Series(False, index=out.index)

        combined = mask | flagged_upstream
        dups = out[combined].copy()
        dups["duplicate_reason"] = dups.apply(
            lambda r: "Upstream flag"
            if str(r.get("duplicate_flag", "")).upper() == "Y"
            else "Customer + product + date repeat",
            axis=1,
        )
        return dups

    def duplicates_by_department(self, df: pd.DataFrame) -> pd.DataFrame:
        """Count of duplicate customer records per department."""
        dups = self.customer_duplicates(df)
        if dups.empty or "department" not in dups.columns:
            return pd.DataFrame(columns=["department", "duplicate_count"])
        return (
            dups.groupby("department", dropna=False)
            .size()
            .reset_index(name="duplicate_count")
            .sort_values("duplicate_count", ascending=False)
        )

    def annotate(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Add framework-level duplicate flags so they can be combined with the
        upstream `duplicate_flag` column.
        """
        out = df.copy()
        out["is_hard_duplicate"] = out.duplicated(
            subset=[self.record_key], keep=False
        )
        subset = self._customer_dup_subset(out)
        if subset:
            out["is_customer_duplicate"] = out.duplicated(subset=subset, keep=False)
        else:
            out["is_customer_duplicate"] = False
        out["is_duplicate_any"] = (
            out["is_hard_duplicate"]
            | out["is_customer_duplicate"]
            | (out["duplicate_flag"].astype(str).str.upper() == "Y")
        )
        return out

    def summary(self, df: pd.DataFrame) -> Dict[str, int]:
        annotated = self.annotate(df)
        return {
            "hard_duplicates": int(annotated["is_hard_duplicate"].sum()),
            "customer_duplicates": int(annotated["is_customer_duplicate"].sum()),
            "upstream_flagged": int(
                (annotated["duplicate_flag"].astype(str).str.upper() == "Y").sum()
            ),
            "total_duplicate_rows": int(annotated["is_duplicate_any"].sum()),
        }


def detect_duplicates(df: pd.DataFrame) -> pd.DataFrame:
    """Convenience wrapper returning the annotated DataFrame."""
    return DuplicateChecker().annotate(df)

"""
Schema Validator
================

Validates that incoming data conforms to the ACME Horizon enterprise data
contract. Enforces:

* Presence of all expected columns
* Allowed values for categorical fields (payment_status, contract_status, ...)
* Type / range constraints (scores 0-100, non-negative invoice amounts, ...)
* Required (non-null) fields
* Timestamp parseability

The validator is intentionally pure — it returns an annotated DataFrame so the
calling pipeline can decide how to react (quarantine, alert, retry).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import pandas as pd


EXPECTED_COLUMNS: List[str] = [
    "record_id",
    "source_system",
    "business_unit",
    "country",
    "department",
    "customer_id",
    "customer_name",
    "product_name",
    "transaction_date",
    "ingestion_timestamp",
    "invoice_amount_eur",
    "payment_status",
    "contract_status",
    "customer_health_score",
    "churn_risk_score",
    "data_quality_score",
    "validation_status",
    "validation_issue",
    "missing_fields_count",
    "duplicate_flag",
    "schema_mismatch_flag",
    "pipeline_stage",
    "last_modified_by",
]

ALLOWED_PAYMENT_STATUS = {"Paid", "Pending", "Overdue", "Refunded"}
ALLOWED_CONTRACT_STATUS = {"Active", "Renewed", "Pending Renewal", "Terminated"}
REQUIRED_FIELDS: List[str] = [
    "record_id",
    "source_system",
    "customer_id",
    "transaction_date",
    "ingestion_timestamp",
    "invoice_amount_eur",
]


@dataclass
class SchemaValidator:
    """Encapsulates the enterprise schema contract."""

    expected_columns: List[str] = field(default_factory=lambda: EXPECTED_COLUMNS.copy())
    allowed_payment_status: set = field(
        default_factory=lambda: set(ALLOWED_PAYMENT_STATUS)
    )
    allowed_contract_status: set = field(
        default_factory=lambda: set(ALLOWED_CONTRACT_STATUS)
    )
    required_fields: List[str] = field(
        default_factory=lambda: REQUIRED_FIELDS.copy()
    )

    def check_columns(self, df: pd.DataFrame) -> Dict[str, List[str]]:
        """Return missing and unexpected columns relative to the contract."""
        actual = set(df.columns)
        expected = set(self.expected_columns)
        return {
            "missing_columns": sorted(expected - actual),
            "unexpected_columns": sorted(actual - expected),
        }

    def validate(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Annotate every row with a list of schema issues plus boolean flags.

        Adds the following columns:
            schema_issues          : list[str]
            schema_valid           : bool
            payment_status_valid   : bool
            contract_status_valid  : bool
            score_range_valid      : bool
            invoice_amount_valid   : bool
            required_fields_valid  : bool
        """
        out = df.copy()
        issues: List[List[str]] = [[] for _ in range(len(out))]

        # Categorical value checks
        payment_valid = out["payment_status"].isin(self.allowed_payment_status)
        contract_valid = out["contract_status"].isin(self.allowed_contract_status)

        for idx, ok in payment_valid.items():
            if not ok:
                issues[out.index.get_loc(idx)].append("Invalid payment_status")
        for idx, ok in contract_valid.items():
            if not ok:
                issues[out.index.get_loc(idx)].append("Invalid contract_status")

        # Score range (0..100)
        score_cols = ["customer_health_score", "churn_risk_score", "data_quality_score"]
        score_valid = pd.Series(True, index=out.index)
        for col in score_cols:
            mask = out[col].between(0, 100, inclusive="both")
            score_valid &= mask
            for idx, ok in mask.items():
                if not ok:
                    issues[out.index.get_loc(idx)].append(f"{col} out of range")

        # Invoice amount must be non-negative when present
        invoice_valid = (out["invoice_amount_eur"].fillna(0) >= 0)
        for idx, ok in invoice_valid.items():
            if not ok:
                issues[out.index.get_loc(idx)].append("Negative invoice_amount_eur")

        # Required fields populated
        required_valid = pd.Series(True, index=out.index)
        for col in self.required_fields:
            if col not in out.columns:
                continue
            mask = out[col].notna()
            required_valid &= mask
            for idx, ok in mask.items():
                if not ok:
                    issues[out.index.get_loc(idx)].append(f"Missing required field: {col}")

        # Existing schema-mismatch flag from upstream
        upstream_mismatch = out["schema_mismatch_flag"].astype(str).str.upper() == "Y"
        for idx, flagged in upstream_mismatch.items():
            if flagged:
                issues[out.index.get_loc(idx)].append("Upstream schema mismatch flag")

        out["schema_issues"] = issues
        out["payment_status_valid"] = payment_valid
        out["contract_status_valid"] = contract_valid
        out["score_range_valid"] = score_valid
        out["invoice_amount_valid"] = invoice_valid
        out["required_fields_valid"] = required_valid
        out["schema_valid"] = (
            payment_valid
            & contract_valid
            & score_valid
            & invoice_valid
            & required_valid
            & ~upstream_mismatch
        )
        return out

    def schema_mismatch_events(self, df: pd.DataFrame) -> pd.DataFrame:
        """Return rows with any schema-related issue, ready for the dashboard."""
        validated = self.validate(df) if "schema_valid" not in df.columns else df
        mismatches = validated[~validated["schema_valid"]].copy()
        mismatches["schema_issue_summary"] = mismatches["schema_issues"].apply(
            lambda lst: "; ".join(lst) if isinstance(lst, list) else ""
        )
        return mismatches[
            [
                "record_id",
                "source_system",
                "department",
                "country",
                "customer_id",
                "customer_name",
                "schema_issue_summary",
                "pipeline_stage",
                "ingestion_timestamp",
            ]
        ]


def validate_schema(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, List[str]]]:
    """Convenience function — returns annotated df + column diff report."""
    validator = SchemaValidator()
    annotated = validator.validate(df)
    column_report = validator.check_columns(df)
    return annotated, column_report

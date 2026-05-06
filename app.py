"""
ACME Horizon — Enterprise Data Quality Audit Dashboard
======================================================

A Streamlit dashboard that runs the full validation pipeline against the
enterprise audit dataset and presents:

* Top-of-page KPIs (records, pass/fail counts, average quality score)
* Validation status distribution & quality score histogram
* Source-system failure rates & missing-fields trend
* Duplicate records by department
* Tables for failed validations, duplicate customers and schema mismatches
* Multi-dimensional filters (department, country, source system, status)
* One-click report export to the `reports/` folder

Run it with:

    streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from utils.data_loader import load_audit_dataset, run_full_validation
from utils.metrics import (
    compute_top_metrics,
    missing_fields_trend,
    quality_score_distribution,
    source_failure_rates,
    status_distribution,
)
from utils.reporting import (
    build_failed_records_report,
    build_quality_score_report,
    build_validation_summary,
    export_all_reports,
)
from validators.duplicate_checker import DuplicateChecker
from validators.quality_scoring import QualityScorer
from validators.schema_validator import SchemaValidator


# ---------------------------------------------------------------------------
# Page configuration & styling
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="ACME Horizon — Data Quality Audit",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .main > div { padding-top: 1rem; }
    .block-container { padding-top: 1.5rem; padding-bottom: 2rem; max-width: 1400px; }
    h1, h2, h3 { color: #0f172a; font-weight: 600; }
    .audit-header {
        background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
        color: #f8fafc;
        padding: 1.5rem 2rem;
        border-radius: 14px;
        margin-bottom: 1.5rem;
        box-shadow: 0 4px 24px rgba(15, 23, 42, 0.18);
    }
    .audit-header h1 { color: #f8fafc; margin: 0; font-size: 1.8rem; letter-spacing: -0.01em; }
    .audit-header p { color: #cbd5e1; margin: 0.4rem 0 0 0; font-size: 0.95rem; }
    .metric-card {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-left: 5px solid #1e3a8a;
        padding: 1.1rem 1.3rem;
        border-radius: 10px;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
        height: 100%;
    }
    .metric-card .label {
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #475569;
        font-weight: 600;
        margin-bottom: 0.4rem;
    }
    .metric-card .value {
        font-size: 1.95rem;
        font-weight: 700;
        color: #0f172a;
        line-height: 1.1;
    }
    .metric-card .delta { font-size: 0.85rem; color: #64748b; margin-top: 0.3rem; }
    .metric-card.success { border-left-color: #15803d; }
    .metric-card.warning { border-left-color: #b45309; }
    .metric-card.danger  { border-left-color: #b91c1c; }
    .section-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 1.2rem 1.4rem;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
    }
    .stDataFrame, .stTable { border-radius: 8px; overflow: hidden; }
    .stTabs [data-baseweb="tab-list"] { gap: 4px; }
    .stTabs [data-baseweb="tab"] {
        background: #f1f5f9;
        border-radius: 8px 8px 0 0;
        padding: 0.55rem 1.1rem;
        font-weight: 500;
    }
    .stTabs [aria-selected="true"] { background: #1e3a8a; color: #ffffff; }
    section[data-testid="stSidebar"] { background-color: #f8fafc; }
    .stDownloadButton button {
        background: #1e3a8a;
        color: #ffffff;
        border-radius: 8px;
        border: none;
        padding: 0.45rem 1rem;
    }
    .stDownloadButton button:hover { background: #1e40af; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Cached data loading
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner="Running validation pipeline...")
def _load_and_validate() -> pd.DataFrame:
    raw = load_audit_dataset()
    return run_full_validation(raw)


def _metric_card(label: str, value: str, variant: str = "primary", delta: str = "") -> str:
    return (
        f'<div class="metric-card {variant}">'
        f'<div class="label">{label}</div>'
        f'<div class="value">{value}</div>'
        f'<div class="delta">{delta}</div>'
        f'</div>'
    )


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="audit-header">
        <h1>ACME Horizon · Enterprise Data Quality Audit</h1>
        <p>Validation engine, quality scoring & anomaly intelligence for the global revenue data lake</p>
    </div>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Load + validate data
# ---------------------------------------------------------------------------
try:
    df = _load_and_validate()
except FileNotFoundError as exc:
    st.error(str(exc))
    st.stop()


# ---------------------------------------------------------------------------
# Sidebar — Filters
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### Audit Filters")
    st.caption("Refine the dataset visible across every panel.")

    departments = sorted(df["department"].dropna().unique().tolist())
    countries = sorted(df["country"].dropna().unique().tolist())
    sources = sorted(df["source_system"].dropna().unique().tolist())
    statuses = sorted(df["validation_status"].dropna().unique().tolist())

    sel_departments = st.multiselect("Department", departments, default=departments)
    sel_countries = st.multiselect("Country", countries, default=countries)
    sel_sources = st.multiselect("Source System", sources, default=sources)
    sel_statuses = st.multiselect("Validation Status", statuses, default=statuses)

    st.markdown("---")
    st.markdown("### Reports")
    if st.button("Export reports to `reports/`", use_container_width=True):
        paths = export_all_reports(df)
        st.success("Reports written:")
        for name, p in paths.items():
            st.code(str(Path(p).relative_to(Path.cwd())) if Path(p).is_absolute() else str(p), language="text")

    st.markdown("---")
    st.caption(
        "Pipeline stages: schema ▸ duplicate ▸ anomaly ▸ scoring. "
        "Composite score weights live in `validators/quality_scoring.py`."
    )

filtered = df[
    df["department"].isin(sel_departments)
    & df["country"].isin(sel_countries)
    & df["source_system"].isin(sel_sources)
    & df["validation_status"].isin(sel_statuses)
].copy()


# ---------------------------------------------------------------------------
# Top KPIs
# ---------------------------------------------------------------------------
metrics = compute_top_metrics(filtered)

c1, c2, c3, c4, c5 = st.columns(5)
c1.markdown(
    _metric_card(
        "Total Records",
        f"{metrics['total_records']:,}",
        delta=f"of {len(df):,} loaded",
    ),
    unsafe_allow_html=True,
)
c2.markdown(
    _metric_card(
        "Passed Validations",
        f"{metrics['passed_validations']:,}",
        variant="success",
        delta=f"{metrics['dataset_health_pct']}% dataset health",
    ),
    unsafe_allow_html=True,
)
c3.markdown(
    _metric_card(
        "Failed Validations",
        f"{metrics['failed_validations']:,}",
        variant="danger",
        delta="critical & high severity",
    ),
    unsafe_allow_html=True,
)
c4.markdown(
    _metric_card(
        "Warnings",
        f"{metrics['warning_validations']:,}",
        variant="warning",
        delta="recoverable issues",
    ),
    unsafe_allow_html=True,
)
c5.markdown(
    _metric_card(
        "Avg Quality Score",
        f"{metrics['avg_quality_score']}",
        delta="0–100 composite scale",
    ),
    unsafe_allow_html=True,
)

st.markdown("&nbsp;")


# ---------------------------------------------------------------------------
# Charts row 1 — status distribution + quality histogram
# ---------------------------------------------------------------------------
left, right = st.columns([1, 1])

with left:
    st.subheader("Validation Status Distribution")
    status_df = status_distribution(filtered)
    if status_df.empty:
        st.info("No records match the current filters.")
    else:
        color_map = {"Passed": "#15803d", "Warning": "#b45309", "Failed": "#b91c1c"}
        fig = px.pie(
            status_df,
            names="validation_status",
            values="count",
            hole=0.55,
            color="validation_status",
            color_discrete_map=color_map,
        )
        fig.update_traces(textposition="outside", textinfo="label+percent")
        fig.update_layout(
            showlegend=True,
            margin=dict(l=10, r=10, t=10, b=10),
            height=360,
            legend=dict(orientation="h", yanchor="bottom", y=-0.15),
        )
        st.plotly_chart(fig, use_container_width=True)

with right:
    st.subheader("Quality Score Histogram")
    scores = quality_score_distribution(filtered)
    if scores.empty:
        st.info("No score data for the current selection.")
    else:
        fig = px.histogram(
            scores,
            nbins=20,
            color_discrete_sequence=["#1e3a8a"],
        )
        fig.update_layout(
            xaxis_title="Composite Record Quality Score",
            yaxis_title="Records",
            bargap=0.05,
            margin=dict(l=10, r=10, t=10, b=10),
            height=360,
            showlegend=False,
        )
        st.plotly_chart(fig, use_container_width=True)


# ---------------------------------------------------------------------------
# Charts row 2 — source failures + missing-fields trend
# ---------------------------------------------------------------------------
left, right = st.columns([1, 1])

with left:
    st.subheader("Source System Failure Rates")
    src = source_failure_rates(filtered)
    if src.empty:
        st.info("No data for the current selection.")
    else:
        fig = px.bar(
            src,
            x="source_system",
            y="failure_rate_pct",
            color="failure_rate_pct",
            color_continuous_scale="Reds",
            text="failure_rate_pct",
            hover_data=["total_records", "failed_records"],
        )
        fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        fig.update_layout(
            xaxis_title="Source System",
            yaxis_title="Failure Rate (%)",
            margin=dict(l=10, r=10, t=10, b=10),
            height=360,
            coloraxis_showscale=False,
        )
        st.plotly_chart(fig, use_container_width=True)

with right:
    st.subheader("Missing Fields Trend")
    trend = missing_fields_trend(filtered)
    if trend.empty or trend["missing_fields"].sum() == 0:
        st.info("No missing fields detected for the current selection.")
    else:
        fig = px.area(
            trend,
            x="ingestion_date",
            y="missing_fields",
            color_discrete_sequence=["#1e3a8a"],
        )
        fig.update_traces(line=dict(width=2.5))
        fig.update_layout(
            xaxis_title="Ingestion Date",
            yaxis_title="Missing Field Count",
            margin=dict(l=10, r=10, t=10, b=10),
            height=360,
        )
        st.plotly_chart(fig, use_container_width=True)


# ---------------------------------------------------------------------------
# Duplicates by department
# ---------------------------------------------------------------------------
st.subheader("Duplicate Records by Department")
dup_dept = DuplicateChecker().duplicates_by_department(filtered)
if dup_dept.empty:
    st.info("No duplicate records detected for the current filter set.")
else:
    fig = px.bar(
        dup_dept,
        x="department",
        y="duplicate_count",
        text="duplicate_count",
        color="duplicate_count",
        color_continuous_scale="Blues",
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(
        xaxis_title="Department",
        yaxis_title="Duplicate Records",
        margin=dict(l=10, r=10, t=10, b=10),
        height=340,
        coloraxis_showscale=False,
    )
    st.plotly_chart(fig, use_container_width=True)


# ---------------------------------------------------------------------------
# Tables — failed, duplicates, schema mismatches
# ---------------------------------------------------------------------------
st.markdown("### Audit Tables")
tab_failed, tab_dups, tab_schema, tab_summary = st.tabs(
    [
        "Failed Validation Records",
        "Duplicate Customers",
        "Schema Mismatch Events",
        "Validation Summary",
    ]
)

with tab_failed:
    failed_df = build_failed_records_report(filtered)
    st.caption(
        f"{len(failed_df):,} records flagged as Failed or Warning. "
        "Sorted by severity ascending then quality score."
    )
    st.dataframe(failed_df, use_container_width=True, height=380)
    st.download_button(
        "Download failed_records.csv",
        failed_df.to_csv(index=False).encode("utf-8"),
        file_name="failed_records.csv",
        mime="text/csv",
    )

with tab_dups:
    dup_df = DuplicateChecker().customer_duplicates(filtered)
    cols = [
        "record_id",
        "source_system",
        "department",
        "customer_id",
        "customer_name",
        "product_name",
        "duplicate_reason",
        "ingestion_timestamp",
    ]
    cols = [c for c in cols if c in dup_df.columns]
    st.caption(f"{len(dup_df):,} potential duplicate customer/product rows.")
    st.dataframe(dup_df[cols], use_container_width=True, height=380)

with tab_schema:
    schema_df = SchemaValidator().schema_mismatch_events(filtered)
    st.caption(
        f"{len(schema_df):,} schema-violation events (invalid types, ranges, or contracts)."
    )
    st.dataframe(schema_df, use_container_width=True, height=380)

with tab_summary:
    summary_df = build_validation_summary(filtered)
    st.caption("KPI roll-up by source system and department.")
    st.dataframe(summary_df, use_container_width=True, height=380)
    st.download_button(
        "Download validation_summary.csv",
        summary_df.to_csv(index=False).encode("utf-8"),
        file_name="validation_summary.csv",
        mime="text/csv",
    )


# ---------------------------------------------------------------------------
# Severity Footer
# ---------------------------------------------------------------------------
st.markdown("### Failure Severity Mix")
sev_df = QualityScorer().severity_breakdown(filtered)
if not sev_df.empty:
    severity_colors = {
        "Critical": "#7f1d1d",
        "High": "#b91c1c",
        "Medium": "#b45309",
        "Low": "#0369a1",
        "None": "#15803d",
    }
    fig = px.bar(
        sev_df,
        x="severity",
        y="count",
        color="severity",
        text="count",
        color_discrete_map=severity_colors,
        category_orders={"severity": ["Critical", "High", "Medium", "Low", "None"]},
    )
    fig.update_traces(textposition="outside")
    fig.update_layout(
        xaxis_title="Severity",
        yaxis_title="Records",
        margin=dict(l=10, r=10, t=10, b=10),
        height=320,
        showlegend=False,
    )
    st.plotly_chart(fig, use_container_width=True)

st.markdown(
    """
    <div style="text-align:center; color:#64748b; font-size:0.85rem; margin-top:1.5rem;">
        ACME Horizon · Data Quality Framework · Built with Python, Pandas, Streamlit & Plotly
    </div>
    """,
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Quality Score Report download (record level)
# ---------------------------------------------------------------------------
qs_df = build_quality_score_report(filtered)
st.download_button(
    "Download quality_score_report.csv",
    qs_df.to_csv(index=False).encode("utf-8"),
    file_name="quality_score_report.csv",
    mime="text/csv",
)

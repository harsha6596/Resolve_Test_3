"""Streamlit UI for running and reviewing local RDR Layer 2 investigations."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import streamlit as st

from harness import mark_active_run_failed, run_incident
from main import load_incident
from config import settings
from remediation import (
    approve_and_execute_change,
    list_change_requests,
    list_pending_changes,
    prepare_change,
    reject_change,
    change_request_as_incident,
    validate_change_request_targets,
)
from runtime_log import get_runtime_logger

logger = get_runtime_logger()


PROJECT_ROOT = Path(__file__).resolve().parent
INCIDENT_FILE = PROJECT_ROOT.parent / "RDR_incidents.txt"
RUNS_DB = PROJECT_ROOT / "data" / "incidents.db"


@st.cache_data
def load_incident_ids() -> list[str]:
    return [f"INC-{number:03d}" for number in range(1, 13)]


def get_incident(incident_id: str):
    if incident_id.startswith("DCR-"):
        return change_request_as_incident(incident_id)
    return load_incident(INCIDENT_FILE, incident_id)


def list_runs() -> list[dict]:
    """Read persisted investigation runs from the harness database."""
    if not RUNS_DB.exists():
        return []

    with sqlite3.connect(RUNS_DB) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT run_id, incident_id, status, started_at, finished_at, report_json "
            "FROM investigation_runs ORDER BY started_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def list_evidence(run_id: str) -> list[dict]:
    """Read evidence collected for one investigation run."""
    if not RUNS_DB.exists():
        return []
    with sqlite3.connect(RUNS_DB) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            "SELECT evidence_id, source, locator, observed_at, observation, artifact "
            "FROM evidence WHERE run_id = ? ORDER BY evidence_id",
            (run_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def list_triggered_sources(run_id: str) -> set[str]:
    """Return specialist sources recorded as active for a run."""
    if not RUNS_DB.exists():
        return set()
    with sqlite3.connect(RUNS_DB) as connection:
        rows = connection.execute(
            "SELECT event_type FROM investigation_events WHERE run_id = ?",
            (run_id,),
        ).fetchall()
    mapping = {
        "browser_check": "browser",
        "database_agent": "database",
        "logs_agent": "logs",
        "docs_agent": "docs",
    }
    return {mapping[row[0]] for row in rows if row[0] in mapping}


def run_investigation_page() -> None:
    st.header("Run Layer 2 Investigation")
    st.caption("Select a synthetic RDR incident and run the evidence-driven harness.")

    change_ids = [item.request_id for item in list_change_requests()]
    incident_id = st.selectbox(
        "Incident or data-change request",
        load_incident_ids() + change_ids,
        format_func=lambda value: f"{value} · data change request" if value.startswith("DCR-") else value,
    )
    incident = get_incident(incident_id)

    with st.expander("Incident details", expanded=True):
        st.write(f"**Title:** {incident.title}")
        st.write(f"**VIN:** {incident.vin or '—'}")
        st.write(f"**Dealer:** {incident.dealer_id or '—'}")
        st.write(f"**Status:** {incident.reported_status or '—'}")
        st.write(incident.description)
        st.markdown("**Support request**")
        st.write(incident.support_request)

    if st.button("Start Investigation", type="primary"):
        logger.info("ui_start incident_id=%s", incident.incident_id)
        with st.spinner("Running manager and specialist agents..."):
            try:
                report = asyncio.run(
                    asyncio.wait_for(
                        run_incident(incident),
                        timeout=settings.investigation_timeout_seconds,
                    )
                )
            except asyncio.TimeoutError:
                mark_active_run_failed(
                    incident.incident_id,
                    f"Investigation timed out after {settings.investigation_timeout_seconds} seconds.",
                )
                st.error(
                    f"Investigation timed out after {settings.investigation_timeout_seconds} seconds. "
                    "Check the dashboard, credentials, and model configuration, then retry."
                )
                logger.error("ui_timeout incident_id=%s", incident.incident_id)
                return
            except Exception as exc:
                logger.exception("ui_error incident_id=%s", incident.incident_id)
                st.error(f"Investigation could not be completed: {exc}")
                return
        st.session_state["last_run_id"] = report.run_id
        st.success(f"Investigation completed: {report.diagnosis_status}")
        st.json(report.model_dump(mode="json"))


def render_report(report: dict) -> None:
    """Render one persisted RCA and its findings."""
    status = report.get("diagnosis_status", "unknown")
    metric_values = [
        ("Diagnosis", status.replace("_", " ").title()),
        ("Supporting", len(report.get("supporting_evidence_ids", []))),
        ("Contradicting", len(report.get("contradicting_evidence_ids", []))),
        ("Uncertainties", len(report.get("uncertainties", []))),
    ]
    metrics = st.columns(4)
    for column, (label, value) in zip(metrics, metric_values):
        with column:
            with st.container(border=True):
                st.metric(label, value)
    if status == "diagnosed":
        st.success("Diagnosed")
    elif status == "inconclusive":
        st.warning("Inconclusive")
    else:
        st.error(status.title())

    st.markdown("### Finding summary")
    with st.container(border=True):
        st.write(report.get("summary", "No summary"))
    col1, col2 = st.columns(2)
    with col1:
        with st.container(border=True):
            st.markdown("#### Cause")
            st.write(report.get("cause") or "Not established")
    with col2:
        with st.container(border=True):
            st.markdown("#### Impact")
            st.write(report.get("impact") or "Unknown")

    st.markdown("### Recommended action")
    with st.container(border=True):
        st.write(report.get("recommended_action", "Not provided"))

    if report.get("contradicting_evidence_ids"):
        with st.expander("Contradicting evidence IDs"):
            st.write(report["contradicting_evidence_ids"])
    if report.get("uncertainties"):
        with st.expander("Uncertainties", expanded=True):
            for uncertainty in report["uncertainties"]:
                st.write(f"- {uncertainty}")
    if report.get("escalation_reason"):
        st.markdown("**Escalation reason**")
        st.warning(report["escalation_reason"])


def results_page() -> None:
    st.header("Investigation Results")
    st.caption("Persisted Layer 2 runs and structured RCA findings.")
    runs = list_runs()
    if not runs:
        st.info("No investigation runs have been persisted yet.")
        return
    current_run = runs[0]
    with st.container(border=True):
        st.markdown("#### Current request")
        request_col, run_col, status_col = st.columns(3)
        request_col.write(current_run["incident_id"])
        run_col.caption(f"Run ID: {current_run['run_id']}")
        status_col.write(current_run["status"].replace("_", " ").title())
    if current_run["report_json"]:
        render_change_requests(current_run["incident_id"])
        render_report(json.loads(current_run["report_json"]))
        evidence = list_evidence(current_run["run_id"])
        triggered_sources = list_triggered_sources(current_run["run_id"])
        st.markdown("### Evidence and findings")
        if triggered_sources:
            for source in ("browser", "database", "logs", "docs"):
                if source not in triggered_sources:
                    continue
                source_items = [item for item in evidence if item["source"] == source]
                if not source_items:
                    with st.container(border=True):
                        st.markdown(f"#### {source.title()} Agent")
                        st.info("Agent triggered, but no evidence was returned.")
                    continue
                with st.container(border=True):
                    header, count = st.columns([4, 1])
                    header.markdown(f"#### {source.title()} Agent")
                    count.caption(f"{len(source_items)} evidence record(s)")
                    for item in source_items:
                        with st.expander(
                            f"{item['evidence_id']} · {item['locator']}",
                            expanded=(source == "browser"),
                        ):
                            st.write(item["observation"])
                            st.caption(f"Observed: {item['observed_at']}")
                            if source == "browser" and item.get("artifact"):
                                screenshot = Path(item["artifact"])
                                if screenshot.is_file():
                                    st.image(
                                        str(screenshot),
                                        caption="Browser Agent screenshot",
                                        width="stretch",
                                    )
        else:
            st.info("No evidence records were persisted for this run.")
    else:
        if current_run["status"] == "investigating":
            st.warning("This investigation is still running. Return to Run Investigation or wait for the configured timeout.")
        else:
            st.info("This run has no persisted RCA report.")


def render_change_requests(request_id: str) -> None:
    """Render the human approval queue for allowlisted data corrections."""
    if not request_id.startswith("DCR-"):
        return
    st.markdown("## Data-change requests")
    st.caption(
        "Prepare a verified correction, review the exact old/new values, then approve it. "
        "Blocked lifecycle and identity changes cannot be executed here."
    )
    requests = [item for item in list_change_requests() if item.request_id == request_id]
    target_problems = validate_change_request_targets()
    if target_problems:
        st.error("Database seed validation failed: " + "; ".join(target_problems))
    eligible = [item for item in requests if item.policy_status == "eligible"]
    if not eligible:
        st.error("This data-change request is blocked by the remediation policy.")
        return
    selected = eligible[0]
    with st.expander("Request details"):
        st.write(selected.description)
        st.caption(f"Policy: {selected.policy_reason}")
    if st.button("Prepare for human approval", key="prepare_change"):
        try:
            prepare_change(selected.request_id)
            st.success(f"{selected.request_id} is pending approval.")
            st.rerun()
        except (ValueError, PermissionError) as exc:
            st.error(str(exc))

    pending = [item for item in list_pending_changes() if item.request_id == request_id]
    if pending:
        st.markdown("### Pending approvals")
        for change in pending:
            with st.container(border=True):
                st.markdown(f"#### {change.request_id} · Awaiting approval")
                c1, c2, c3, c4 = st.columns(4)
                c1.metric("VIN", change.vin)
                c2.metric("Field", change.field)
                c3.metric("Current", change.old_value or "—")
                c4.metric("Proposed", change.new_value)
                st.caption(f"Expected row version: {change.row_version}")
                approve, reject = st.columns(2)
                if approve.button("Approve and execute", key=f"approve_{change.request_id}", type="primary"):
                    try:
                        result = approve_and_execute_change(change.request_id)
                        st.success(f"{result.request_id} updated successfully.")
                        st.rerun()
                    except (ValueError, PermissionError, RuntimeError) as exc:
                        st.error(str(exc))
                if reject.button("Reject", key=f"reject_{change.request_id}"):
                    reject_change(change.request_id)
                    st.warning(f"{change.request_id} rejected.")
                    st.rerun()
    else:
        st.info("No data-change requests are awaiting approval.")




st.set_page_config(page_title="RDR Layer 2 Harness", layout="wide")
st.title("RDR Autonomous L2 Support Harness")
page = st.sidebar.radio("Page", ["Run Investigation", "Results & Findings"])

if page == "Run Investigation":
    run_investigation_page()
else:
    results_page()

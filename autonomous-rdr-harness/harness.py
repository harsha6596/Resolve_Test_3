"""Lifecycle, persistence, and budget enforcement for Layer 2 runs."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from agents import Runner, set_tracing_disabled

set_tracing_disabled(True)

from config import settings
from layer1 import resolve_layer1
from memory import create_context, memory_summary, save_context, session_for
from runtime_log import get_runtime_logger

logger = get_runtime_logger()
from orchestrator import create_manager_agent, create_runtime
from schemas import Incident, RootCauseAnalysis
from specialists.browser_agent import browser_agent
from tools.database_tools import connect_readonly, execute_readonly_query
from tools.log_tools import analyze_log_events, list_log_files
from tools.retrieval_tools import search_knowledge


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def initialize_harness_database() -> None:
    """Create minimal harness-owned persistence tables idempotently."""

    settings.incidents_db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS investigation_runs (
                run_id TEXT PRIMARY KEY,
                incident_id TEXT NOT NULL,
                status TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                report_json TEXT
            );
            CREATE TABLE IF NOT EXISTS evidence (
                evidence_id TEXT PRIMARY KEY,
                incident_id TEXT NOT NULL,
                run_id TEXT NOT NULL,
                source TEXT NOT NULL,
                locator TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                observation TEXT NOT NULL,
                artifact TEXT,
                supports_diagnosis INTEGER
            );
            CREATE TABLE IF NOT EXISTS investigation_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(evidence)")
        }
        if "artifact" not in columns:
            connection.execute("ALTER TABLE evidence ADD COLUMN artifact TEXT")


def mark_active_run_failed(incident_id: str, reason: str) -> None:
    """Close a run interrupted by the UI timeout or process cancellation."""
    initialize_harness_database()
    logger.error("run_failed incident_id=%s reason=%s", incident_id, reason)
    report = RootCauseAnalysis(
        incident_id=incident_id,
        run_id="interrupted",
        diagnosis_status="failed",
        summary="Investigation was interrupted before an RCA was produced.",
        cause=None,
        impact=None,
        supporting_evidence_ids=[],
        contradicting_evidence_ids=[],
        uncertainties=[reason],
        recommended_action="Retry the investigation after checking credentials and service availability.",
        escalation_reason=reason,
    )
    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            "UPDATE investigation_runs SET status = 'failed', finished_at = ?, report_json = ? "
            "WHERE incident_id = ? AND status = 'investigating'",
            (_utc_now(), report.model_dump_json(), incident_id),
        )


def _event(run_id: str, event_type: str, message: str) -> None:
    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            "INSERT INTO investigation_events "
            "(run_id, event_type, message, created_at) VALUES (?, ?, ?, ?)",
            (run_id, event_type, message, _utc_now()),
        )


def _evidence(
    run_id: str,
    incident: Incident,
    source: str,
    locator: str,
    observation: str,
    supports_diagnosis: bool | None = None,
    artifact: str | None = None,
) -> str:
    """Persist one trusted evidence record and return its server ID."""

    with sqlite3.connect(settings.incidents_db_path) as connection:
        next_id = connection.execute(
            "SELECT COUNT(*) + 1 FROM evidence WHERE run_id = ?", (run_id,)
        ).fetchone()[0]
        evidence_id = f"EV-{run_id[:8]}-{next_id:03d}"
        connection.execute(
            "INSERT INTO evidence "
            "(evidence_id, incident_id, run_id, source, locator, observed_at, "
            "observation, artifact, supports_diagnosis) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                evidence_id,
                incident.incident_id,
                run_id,
                source,
                locator,
                _utc_now(),
                observation,
                artifact,
                None if supports_diagnosis is None else int(supports_diagnosis),
            ),
        )
    return evidence_id


def _collect_preflight_evidence(incident: Incident, run_id: str) -> list[dict[str, str]]:
    """Collect bounded deterministic evidence before manager execution."""

    collected: list[dict[str, str]] = []

    if incident.vin or incident.submission_id or incident.rdr_id:
        _event(run_id, "database_agent", "Database Agent triggered for incident identifiers")
        connection = connect_readonly(settings.rdr_db_path)
        try:
            result = execute_readonly_query(
                connection,
                """
                SELECT vin, dealer_id, submission_id, rdr_id, status,
                       transaction_state, retry_count, last_error,
                       correlation_id, source_type
                FROM rdr_records
                WHERE vin = ? OR submission_id = ? OR rdr_id = ?
                LIMIT 5
                """,
                (incident.vin, incident.submission_id, incident.rdr_id),
            )
        finally:
            connection.close()

        for row in result.rows:
            evidence_id = _evidence(
                run_id,
                incident,
                "database",
                "data/rdr.db:rdr_records",
                "RDR record: " + json.dumps(row, sort_keys=True),
                supports_diagnosis=True,
            )
            collected.append({"evidence_id": evidence_id, "observation": result.rows[0].get("status", "record found")})

    identifiers = [
        value for value in (incident.vin, incident.submission_id, incident.rdr_id) if value
    ]
    if identifiers:
        _event(run_id, "logs_agent", "Logs Agent triggered for incident correlation")
        for filename in list_log_files(settings.log_dir):
            result = analyze_log_events(
                settings.log_dir,
                [filename],
                search_terms=identifiers[:1],
                max_records=25,
            )
            if not result.records:
                continue
            for record in result.records[:10]:
                evidence_id = _evidence(
                    run_id,
                    incident,
                    "logs",
                    f"data/logs/{record.file}:line {record.line_number}",
                    record.message or json.dumps(record.fields, sort_keys=True),
                    supports_diagnosis=None,
                )
                collected.append({
                    "evidence_id": evidence_id,
                    "observation": record.message or "log event",
                })

    terms = [term for term in (incident.reported_status, incident.title) if term]
    _event(run_id, "docs_agent", "Docs Agent triggered for contextual retrieval")
    try:
        matches = search_knowledge(settings.knowledge_dir, terms[:1], max_matches=5)
    except Exception as exc:
        _event(run_id, "source_unavailable", f"Documentation retrieval unavailable: {exc}")
        matches = ()
    for match in matches:
        evidence_id = _evidence(
            run_id,
            incident,
            "docs",
            f"data/knowledge/{match.document}:lines {match.line_start}-{match.line_end}",
            match.excerpt,
            supports_diagnosis=None,
        )
        collected.append({"evidence_id": evidence_id, "observation": match.excerpt})

    return collected


def _validate_report(report: RootCauseAnalysis, incident: Incident, run_id: str) -> RootCauseAnalysis:
    """Ensure RCA evidence references belong to this incident run."""

    cited = report.supporting_evidence_ids + report.contradicting_evidence_ids
    with sqlite3.connect(settings.incidents_db_path) as connection:
        valid = {
            row[0]
            for row in connection.execute(
                "SELECT evidence_id FROM evidence WHERE run_id = ? AND incident_id = ?",
                (run_id, incident.incident_id),
            )
        }

    invalid = sorted(set(cited) - valid)
    if report.diagnosis_status == "diagnosed" and not report.supporting_evidence_ids:
        invalid.append("diagnosed RCA has no supporting evidence")
    if invalid:
        return report.model_copy(
            update={
                "diagnosis_status": "inconclusive",
                "uncertainties": report.uncertainties
                + [f"RCA validation issue: {item}" for item in invalid],
                "escalation_reason": "RCA evidence validation did not pass.",
            }
        )
    return report


async def _run_mandatory_browser_check(
    incident: Incident,
    run_id: str,
    runtime,
) -> dict[str, str]:
    """Run Browser Agent once for every investigation and persist its result."""

    task = json.dumps(
        {
            "instruction": "Perform the mandatory read-only dashboard check.",
            "incident": incident.model_dump(mode="json"),
            "required_actions": [
                "Open the configured RDR dashboard.",
                "Authenticate if credentials are configured.",
                "Search by VIN when available.",
                "Report visible status and error information.",
                "Report unavailable UI access honestly.",
            ],
            "required_tool": "When a VIN is available, call search_dashboard_by_vin; do not only inspect the login page.",
        },
        indent=2,
    )

    try:
        logger.info("browser_start incident_id=%s run_id=%s", incident.incident_id, run_id)
        result = await Runner.run(
            browser_agent,
            task,
            context=runtime,
            max_turns=settings.max_specialist_turns,
        )
        observation = str(result.final_output)
        status = "completed"
    except Exception as exc:
        observation = f"Browser Agent unavailable: {exc}"
        status = "unavailable"
        logger.exception("browser_error incident_id=%s run_id=%s", incident.incident_id, run_id)

    evidence_id = _evidence(
        run_id,
        incident,
        "browser",
        runtime.app_url or "browser origin not configured",
        observation,
        supports_diagnosis=None,
        artifact=(
            str(settings.artifact_dir / "screenshots" / f"browser-search-{incident.vin}.png")
            if incident.vin
            else None
        ),
    )
    _event(run_id, "browser_check", f"Mandatory Browser Agent check: {status}")
    return {
        "status": status,
        "evidence_id": evidence_id,
        "observation": observation,
    }


async def run_investigation(incident: Incident) -> RootCauseAnalysis:
    """Run one bounded manager investigation and persist its RCA."""

    logger.info("investigation_start incident_id=%s", incident.incident_id)
    initialize_harness_database()
    run_id = uuid4().hex
    incident_memory = create_context(incident, run_id)
    started_at = _utc_now()
    manager = create_manager_agent()
    runtime = create_runtime()

    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            "INSERT INTO investigation_runs "
            "(run_id, incident_id, status, started_at) VALUES (?, ?, ?, ?)",
            (run_id, incident.incident_id, "investigating", started_at),
        )

    _event(run_id, "run_started", f"Started investigation for {incident.incident_id}")
    browser_finding = await _run_mandatory_browser_check(
        incident,
        run_id,
        runtime,
    )
    incident_memory.evidence_ids.append(browser_finding["evidence_id"])
    incident_memory.completed_tasks.append("browser_investigation")
    incident_memory.investigation_status = "investigating"
    save_context(incident_memory)
    preflight = _collect_preflight_evidence(incident, run_id)
    _event(run_id, "evidence_collected", f"Collected {len(preflight)} preflight evidence records")

    prompt = json.dumps(
        {
            "run_id": run_id,
            "incident": incident.model_dump(mode="json"),
            "mandatory_browser_finding": browser_finding,
            "preflight_evidence": preflight,
            "short_term_memory": memory_summary(incident_memory),
            "instruction": "Investigate this incident and return a structured RCA.",
        },
        indent=2,
    )

    try:
        logger.info("manager_start incident_id=%s run_id=%s", incident.incident_id, run_id)
        result = await Runner.run(
            manager,
            prompt,
            context=runtime,
            max_turns=settings.max_manager_turns,
            session=session_for(incident.incident_id),
        )
        report = result.final_output
        if not isinstance(report, RootCauseAnalysis):
            raise TypeError("manager did not return RootCauseAnalysis")
    except Exception as exc:
        logger.exception("manager_error incident_id=%s run_id=%s", incident.incident_id, run_id)
        report = RootCauseAnalysis(
            incident_id=incident.incident_id,
            run_id=run_id,
            diagnosis_status="failed",
            summary="Investigation could not be completed.",
            cause=None,
            impact=None,
            supporting_evidence_ids=[],
            contradicting_evidence_ids=[],
            uncertainties=[str(exc)],
            recommended_action="Escalate for manual investigation.",
            escalation_reason="Harness or manager execution failed.",
        )

    report = report.model_copy(update={"incident_id": incident.incident_id, "run_id": run_id})
    report = _validate_report(report, incident, run_id)
    incident_memory.rca_summary = report.summary
    incident_memory.investigation_status = report.diagnosis_status
    save_context(incident_memory)
    logger.info("investigation_end incident_id=%s run_id=%s status=%s", incident.incident_id, run_id, report.diagnosis_status)
    _event(run_id, "run_finished", f"Finished with status {report.diagnosis_status}")
    status = report.diagnosis_status
    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            "UPDATE investigation_runs SET status = ?, finished_at = ?, report_json = ? "
            "WHERE run_id = ?",
            (status, _utc_now(), report.model_dump_json(), run_id),
        )

    report_dir = settings.artifact_dir / "reports" / incident.incident_id / run_id
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "rca.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report


async def _run_incident(incident: Incident) -> RootCauseAnalysis:
    """Try Layer 1 first, then fall back to the full Layer 2 harness."""

    layer1_result = await resolve_layer1(incident)
    if not layer1_result.resolved:
        return await run_investigation(incident)

    initialize_harness_database()
    run_id = uuid4().hex
    now = _utc_now()
    evidence_ids: list[str] = []
    for source in layer1_result.source_evidence_ids:
        evidence_ids.append(
            _evidence(
                run_id,
                incident,
                "docs",
                str(source),
                "Layer 1 retrieved an applicable approved knowledge source.",
                supports_diagnosis=True,
            )
        )

    report = RootCauseAnalysis(
        incident_id=incident.incident_id,
        run_id=run_id,
        diagnosis_status="diagnosed",
        summary=layer1_result.summary,
        cause=layer1_result.summary,
        impact=None,
        supporting_evidence_ids=evidence_ids,
        contradicting_evidence_ids=[],
        uncertainties=layer1_result.applicability_notes,
        recommended_action=layer1_result.recommended_action,
        escalation_reason=None,
    )

    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            "INSERT INTO investigation_runs "
            "(run_id, incident_id, status, started_at, finished_at, report_json) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                run_id,
                incident.incident_id,
                "layer1_resolved",
                now,
                _utc_now(),
                report.model_dump_json(),
            ),
        )

    report_dir = settings.artifact_dir / "reports" / incident.incident_id / run_id
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "rca.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report


async def run_incident(incident: Incident) -> RootCauseAnalysis:
    """Run one investigation without external tracing."""
    return await _run_incident(incident)

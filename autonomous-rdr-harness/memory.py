"""Lightweight incident-specific short-term memory."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from agents import SQLiteSession

from config import settings
from schemas import AgentFinding, Incident, IncidentContext


def initialize_memory() -> None:
    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS incident_memory (
            incident_id TEXT PRIMARY KEY, context_json TEXT NOT NULL, updated_at TEXT NOT NULL
        )""")


def create_context(incident: Incident, run_id: str) -> IncidentContext:
    context = IncidentContext(
        incident=incident,
        run_id=run_id,
        relevant_entity_ids=[value for value in (incident.vin, incident.dealer_id, incident.submission_id, incident.rdr_id) if value],
    )
    save_context(context)
    return context


def save_context(context: IncidentContext) -> None:
    initialize_memory()
    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            "INSERT OR REPLACE INTO incident_memory VALUES (?, ?, ?)",
            (context.incident.incident_id, context.model_dump_json(), datetime.now(timezone.utc).isoformat()),
        )


def load_context(incident_id: str) -> IncidentContext | None:
    initialize_memory()
    with sqlite3.connect(settings.incidents_db_path) as connection:
        row = connection.execute("SELECT context_json FROM incident_memory WHERE incident_id = ?", (incident_id,)).fetchone()
    return IncidentContext.model_validate_json(row[0]) if row else None


def add_finding(context: IncidentContext, finding: AgentFinding) -> None:
    context.findings = [item for item in context.findings if item.specialist != finding.specialist]
    context.findings.append(finding)
    context.completed_tasks.append(f"{finding.specialist}_investigation")
    context.evidence_ids.extend(item for item in finding.evidence_ids if item not in context.evidence_ids)
    save_context(context)


def memory_summary(context: IncidentContext) -> str:
    return json.dumps({
        "entities": context.relevant_entity_ids,
        "completed_tasks": context.completed_tasks,
        "findings": [item.model_dump(mode="json") for item in context.findings],
        "evidence_ids": context.evidence_ids,
        "hitl_status": context.hitl_status,
    }, indent=2)


def session_for(incident_id: str) -> SQLiteSession:
    initialize_memory()
    return SQLiteSession(f"incident-{incident_id}", db_path=Path(settings.incidents_db_path))

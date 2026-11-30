"""HITL-gated, allowlisted RDR data corrections."""

from __future__ import annotations

import sqlite3
import re
from datetime import datetime, timezone
from pathlib import Path

from config import settings
from memory import load_context, save_context
from schemas import DataChangeRequest, Incident, PendingChange


DATA_CHANGE_FILE = settings.project_root.parent / "data_change_incidents.txt"

# These are deliberately narrow synthetic test operations. Status, VIN, dealer,
# retry history, and transaction lifecycle changes are never directly writable.
REQUEST_SPECS = {
    "DCR-001": ("customer_name", "Avery C. Collins"),
    "DCR-002": ("delivery_date", "2026-11-22"),
    "DCR-003": ("sale_type", "RETAIL"),
    "DCR-004": ("dealer_id", "DLR-1042"),
    "DCR-005": ("status", "COMPLETED"),
    "DCR-006": ("status", "COMPLETED"),
    "DCR-007": ("retry_count", "0"),
    "DCR-008": ("vin", "4T1R11AK9TA900111"),
    "DCR-009": ("sale_type", "RETAIL"),
    "DCR-010": ("status", "CANCELLED"),
    "DCR-011": ("customer_name", "Sameera Khan"),
    "DCR-012": ("status", "COMPLETED"),
}

ALLOWED_FIELDS = {"customer_name", "delivery_date", "sale_type"}


def _parse_requests() -> list[DataChangeRequest]:
    """Parse the supplied synthetic data-change ticket file."""

    text = DATA_CHANGE_FILE.read_text(encoding="utf-8")
    blocks = text.split("\n\n")
    requests: list[DataChangeRequest] = []

    for block in blocks:
        header = next((line for line in block.splitlines() if line.startswith("DCR-")), None)
        if not header:
            continue
        request_id, title = header.split(" | ", 1)
        field, proposed = REQUEST_SPECS[request_id]
        values = {}
        patterns = {
            "VIN": r"\bVIN\s+([A-HJ-NPR-Z0-9]{17})\b|\b(4T1[A-Z0-9]{14})\b",
            "Dealer": r"\bDealer(?: ID)?[: ]+(DLR-\d+)\b",
            "RDR": r"\bRDR[: ]+(RDR-[A-Z0-9-]+)\b",
            "Submission": r"\bSubmission(?: ID)?[: ]+(SUB-[A-Z0-9-]+)\b",
        }
        for label, pattern in patterns.items():
            match = re.search(pattern, block, re.IGNORECASE)
            if match:
                values[label] = next(group for group in match.groups() if group)
        policy_status = "eligible" if field in ALLOWED_FIELDS else "blocked"
        reason = (
            "Allowlisted correction; exact current value and row version are required."
            if policy_status == "eligible"
            else "Direct lifecycle, identity, VIN, dealer, or retry changes are not permitted."
        )
        requests.append(
            DataChangeRequest(
                request_id=request_id,
                title=title,
                description=block,
                vin=values.get("VIN"),
                dealer_id=values.get("Dealer"),
                submission_id=values.get("Submission"),
                rdr_id=values.get("RDR"),
                field=field,
                proposed_value=proposed,
                policy_status=policy_status,
                policy_reason=reason,
            )
        )
    return requests


def list_change_requests() -> list[DataChangeRequest]:
    return _parse_requests()


def change_request_as_incident(request_id: str) -> Incident:
    """Adapt a DCR ticket to the same investigation contract as an incident."""
    request = next(item for item in list_change_requests() if item.request_id == request_id)
    return Incident(
        incident_id=request.request_id,
        title=request.title,
        application="RDR",
        vin=request.vin,
        dealer_id=request.dealer_id,
        submission_id=request.submission_id,
        rdr_id=request.rdr_id,
        description=request.description,
        support_request=request.description,
    )


def validate_change_request_targets() -> list[str]:
    """Return DCR IDs whose referenced database records are missing or mismatched."""
    problems: list[str] = []
    with sqlite3.connect(settings.rdr_db_path) as connection:
        connection.row_factory = sqlite3.Row
        for request in list_change_requests():
            row = connection.execute(
                "SELECT dealer_id, submission_id, rdr_id FROM rdr_records WHERE vin = ?",
                (request.vin,),
            ).fetchone()
            if row is None:
                problems.append(f"{request.request_id}: VIN {request.vin} is missing")
                continue
            for label, expected, actual in (
                ("dealer", request.dealer_id, row["dealer_id"]),
                ("submission", request.submission_id, row["submission_id"]),
                ("RDR", request.rdr_id, row["rdr_id"]),
            ):
                if expected is not None and expected != actual:
                    problems.append(f"{request.request_id}: {label} does not match")
    return problems


def initialize_change_tables() -> None:
    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS change_requests (
                request_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                old_value TEXT,
                new_value TEXT,
                row_version INTEGER,
                approved_by TEXT,
                created_at TEXT NOT NULL,
                approved_at TEXT,
                executed_at TEXT,
                result TEXT
            )
            """
        )


def clear_harness_history() -> None:
    """Clear prototype run/approval history without touching RDR business data."""
    with sqlite3.connect(settings.incidents_db_path) as connection:
        for table in ("change_requests", "investigation_events", "evidence", "investigation_runs", "incident_memory", "agent_messages", "agent_sessions"):
            exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table,),
            ).fetchone()
            if exists:
                connection.execute(f"DELETE FROM {table}")


def prepare_change(request_id: str) -> PendingChange:
    """Read the target row and persist an exact pending change."""

    import json

    initialize_change_tables()
    request = next(item for item in list_change_requests() if item.request_id == request_id)
    if request.policy_status != "eligible":
        raise PermissionError(request.policy_reason)

    with sqlite3.connect(settings.rdr_db_path) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT vin, dealer_id, submission_id, rdr_id, customer_name, "
            "delivery_date, sale_type, row_version FROM rdr_records WHERE vin = ?",
            (request.vin,),
        ).fetchone()
    if row is None:
        raise ValueError(f"target record not found for {request.vin}")
    for label, requested, actual in (
        ("dealer", request.dealer_id, row["dealer_id"]),
        ("submission", request.submission_id, row["submission_id"]),
        ("RDR", request.rdr_id, row["rdr_id"]),
    ):
        if requested is not None and requested != actual:
            raise ValueError(f"{label} does not match the VIN record")

    old_value = row[request.field]
    pending = PendingChange(
        request_id=request.request_id,
        vin=request.vin,
        field=request.field,
        old_value=old_value,
        new_value=request.proposed_value,
        row_version=row["row_version"],
        status="pending",
    )
    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            "INSERT OR REPLACE INTO change_requests "
            "(request_id, status, payload_json, old_value, new_value, row_version, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                request.request_id,
                "pending",
                pending.model_dump_json(),
                str(old_value) if old_value is not None else None,
                request.proposed_value,
                row["row_version"],
                datetime.now(timezone.utc).isoformat(),
            ),
        )
    context = load_context(request.request_id)
    if context:
        context.hitl_status = "pending"
        save_context(context)
    return pending


def list_pending_changes() -> list[PendingChange]:
    import json

    initialize_change_tables()
    with sqlite3.connect(settings.incidents_db_path) as connection:
        rows = connection.execute(
            "SELECT payload_json FROM change_requests WHERE status = 'pending' "
            "ORDER BY created_at DESC"
        ).fetchall()
    return [PendingChange.model_validate(json.loads(row[0])) for row in rows]


def reject_change(request_id: str) -> None:
    initialize_change_tables()
    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            "UPDATE change_requests SET status = 'rejected', result = ? "
            "WHERE request_id = ? AND status = 'pending'",
            ("Rejected by human reviewer", request_id),
        )
    context = load_context(request_id)
    if context:
        context.hitl_status = "rejected"
        save_context(context)


def approve_and_execute_change(
    request_id: str, approved_by: str = "prototype-ui"
) -> PendingChange:
    """Execute one approved allowlisted update with optimistic concurrency."""

    import json

    if not approved_by.strip():
        raise ValueError("approved_by is required")
    initialize_change_tables()
    with sqlite3.connect(settings.incidents_db_path) as connection:
        row = connection.execute(
            "SELECT payload_json FROM change_requests "
            "WHERE request_id = ? AND status = 'pending'",
            (request_id,),
        ).fetchone()
    if row is None:
        raise ValueError("pending change not found")
    pending = PendingChange.model_validate(json.loads(row[0]))

    allowed_columns = {"customer_name", "delivery_date", "sale_type"}
    if pending.field not in allowed_columns:
        raise PermissionError("field is not allowlisted")

    now = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(settings.rdr_db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        cursor = connection.execute(
            f"UPDATE rdr_records SET {pending.field} = ?, "
            "row_version = row_version + 1, last_updated = ? "
            "WHERE vin = ? AND row_version = ? AND "
            f"{pending.field} IS ?",
            (pending.new_value, now, pending.vin, pending.row_version, pending.old_value),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            raise RuntimeError("record changed since approval; update was not applied")
        connection.commit()

    with sqlite3.connect(settings.incidents_db_path) as connection:
        connection.execute(
            "UPDATE change_requests SET status = 'executed', approved_by = ?, "
            "approved_at = ?, executed_at = ?, result = ? WHERE request_id = ?",
            (approved_by, now, now, "Update applied and row version advanced", request_id),
        )
    context = load_context(request_id)
    if context:
        context.hitl_status = "executed"
        save_context(context)
    return pending.model_copy(update={"status": "executed"})

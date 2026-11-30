"""Logs specialist agent for dynamic RDR log investigation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agents import Agent, RunContextWrapper, function_tool

from config import settings
from skill_loader import load_skill
from tools.log_tools import (
    analyze_log_events,
    inspect_log_sample,
    list_log_files,
    retrieve_raw_evidence,
)


@dataclass
class LogsAgentContext:
    """Runtime dependencies available to log tools."""

    log_directory: Path


@function_tool
def discover_log_files(
    context: RunContextWrapper[LogsAgentContext],
) -> list[str]:
    """List available authorized log files."""

    return list(list_log_files(context.context.log_directory))


@function_tool
def sample_log_file(
    context: RunContextWrapper[LogsAgentContext],
    filename: str,
    max_lines: int = 20,
) -> list[str]:
    """Inspect a bounded sample of a log file."""

    return list(
        inspect_log_sample(
            context.context.log_directory,
            filename,
            max_lines=max_lines,
        )
    )


@function_tool
def search_log_events(
    context: RunContextWrapper[LogsAgentContext],
    filenames: list[str],
    search_terms: list[str] | None = None,
    max_records: int = 100,
) -> dict[str, Any]:
    """Search authorized logs and return structured event results."""

    analysis = analyze_log_events(
        context.context.log_directory,
        filenames,
        search_terms=search_terms,
        max_records=max_records,
    )

    return {
        "scanned_lines": analysis.scanned_lines,
        "malformed_lines": analysis.malformed_lines,
        "truncated": analysis.truncated,
        "records": [
            {
                "file": record.file,
                "line_number": record.line_number,
                "timestamp": record.timestamp,
                "severity": record.severity,
                "message": record.message,
                "fields": record.fields,
            }
            for record in analysis.records
        ],
    }


@function_tool
def read_log_evidence(
    context: RunContextWrapper[LogsAgentContext],
    filename: str,
    line_number: int,
) -> str:
    """Retrieve one bounded raw log line for evidence citation."""

    return retrieve_raw_evidence(
        context.context.log_directory,
        filename,
        line_number,
    )


logs_agent = Agent[LogsAgentContext](
    name="RDR Logs Specialist",
    model=settings.logs_model,
    instructions=load_skill("log-investigation"),
    tools=[
        discover_log_files,
        sample_log_file,
        search_log_events,
        read_log_evidence,
    ],
)


def create_logs_agent_context() -> LogsAgentContext:
    """Create the logs specialist runtime context."""

    return LogsAgentContext(
        log_directory=settings.log_dir,
    )

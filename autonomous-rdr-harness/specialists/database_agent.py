"""Database specialist agent for safe RDR data investigation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agents import Agent, RunContextWrapper, function_tool

from config import settings
from skill_loader import load_skill
from tools.database_tools import (
    connect_readonly,
    describe_table,
    execute_readonly_query,
    list_tables,
)


@dataclass
class DatabaseAgentContext:
    """Runtime dependencies available to database tools."""

    database_path: Path


@function_tool
def discover_tables(
    context: RunContextWrapper[DatabaseAgentContext],
) -> list[str]:
    """List available business-data tables."""

    connection = connect_readonly(context.context.database_path)
    try:
        return list(list_tables(connection))
    finally:
        connection.close()


@function_tool
def describe_database_table(
    context: RunContextWrapper[DatabaseAgentContext],
    table: str,
) -> list[dict]:
    """Describe columns for a discovered table."""

    connection = connect_readonly(context.context.database_path)
    try:
        return list(describe_table(connection, table))
    finally:
        connection.close()


@function_tool
def query_rdr_records(
    context: RunContextWrapper[DatabaseAgentContext],
    query: str,
    parameters: list[str] | None = None,
) -> dict:
    """Execute one bounded read-only query against the RDR database."""

    connection = connect_readonly(context.context.database_path)
    try:
        result = execute_readonly_query(
            connection,
            query,
            parameters or [],
            max_rows=100,
        )

        return {
            "columns": list(result.columns),
            "rows": list(result.rows),
            "truncated": result.truncated,
        }
    finally:
        connection.close()


database_agent = Agent[DatabaseAgentContext](
    name="RDR Database Specialist",
    model=settings.database_model,
    instructions=load_skill("database-investigation"),
    tools=[
        discover_tables,
        describe_database_table,
        query_rdr_records,
    ],
)


def create_database_agent_context() -> DatabaseAgentContext:
    """Create the database specialist runtime context."""

    return DatabaseAgentContext(
        database_path=settings.rdr_db_path,
    )

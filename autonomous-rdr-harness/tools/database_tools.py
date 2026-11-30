"""Safe, read-only access to the supplied RDR SQLite database."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


class DatabaseToolError(RuntimeError):
    """Raised when a database operation is invalid or exceeds its limits."""


@dataclass(frozen=True, slots=True)
class QueryResult:
    """Bounded result returned by a read-only query."""

    columns: tuple[str, ...]
    rows: tuple[dict[str, Any], ...]
    truncated: bool


def _authorizer(action: int, arg1: Any = None, *_: Any) -> int:
    """Allow reads only; deny writes, schema changes, and attached databases."""

    allowed = {sqlite3.SQLITE_READ, sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION}
    if action == sqlite3.SQLITE_PRAGMA and arg1 == "table_info":
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY


def connect_readonly(path: Path) -> sqlite3.Connection:
    """Open a SQLite database in read-only mode with query-only protections."""

    resolved = path.resolve()
    if not resolved.is_file():
        raise DatabaseToolError(f"database does not exist: {resolved}")

    uri = f"file:{resolved.as_posix()}?mode=ro"
    try:
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        connection.set_authorizer(_authorizer)
        return connection
    except sqlite3.Error as exc:
        raise DatabaseToolError(f"unable to open database: {resolved}") from exc


def list_tables(connection: sqlite3.Connection) -> tuple[str, ...]:
    """List user tables without exposing SQLite internal tables."""

    try:
        rows = connection.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        ).fetchall()
    except sqlite3.Error as exc:
        raise DatabaseToolError("unable to list database tables") from exc
    return tuple(row[0] for row in rows)


def describe_table(connection: sqlite3.Connection, table: str) -> tuple[dict[str, Any], ...]:
    """Return column metadata for one discovered table."""

    if table not in list_tables(connection):
        raise DatabaseToolError(f"unknown table: {table}")
    try:
        rows = connection.execute(
            'SELECT cid, name, type, "notnull", dflt_value, pk '
            "FROM pragma_table_info(?) ORDER BY cid",
            (table,),
        ).fetchall()
    except sqlite3.Error as exc:
        raise DatabaseToolError(f"unable to describe table: {table}") from exc
    return tuple(dict(row) for row in rows)


def execute_readonly_query(
    connection: sqlite3.Connection,
    query: str,
    parameters: Iterable[Any] = (),
    *,
    max_rows: int = 100,
    timeout_seconds: float = 2.0,
) -> QueryResult:
    """Execute one bounded read query with bound parameters.

    The SQLite authorizer is the enforcement boundary; lexical checks are only
    an early, user-friendly rejection for empty or multi-statement input.
    """

    if max_rows < 1:
        raise DatabaseToolError("max_rows must be at least 1")
    statement = query.strip()
    if not statement:
        raise DatabaseToolError("query cannot be empty")
    if ";" in statement.rstrip(";"):
        raise DatabaseToolError("multiple SQL statements are not allowed")
    if not statement.lower().startswith(("select", "with", "explain")):
        raise DatabaseToolError("only read queries are allowed")

    deadline = time.monotonic() + timeout_seconds
    connection.set_progress_handler(
        lambda: 1 if time.monotonic() >= deadline else 0, 1000
    )
    try:
        cursor = connection.execute(statement, tuple(parameters))
        rows = cursor.fetchmany(max_rows + 1)
        columns = tuple(column[0] for column in cursor.description or ())
        return QueryResult(
            columns=columns,
            rows=tuple(dict(row) for row in rows[:max_rows]),
            truncated=len(rows) > max_rows,
        )
    except sqlite3.Error as exc:
        raise DatabaseToolError(f"read-only query failed: {exc}") from exc
    finally:
        connection.set_progress_handler(None, 0)

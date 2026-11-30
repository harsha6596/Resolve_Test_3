"""Safe, bounded tools for investigating RDR log files."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


class LogToolError(RuntimeError):
    """Raised when a log operation is invalid."""


@dataclass(frozen=True, slots=True)
class LogRecord:
    """One parsed log record with its source location."""

    file: str
    line_number: int
    timestamp: str | None
    severity: str | None
    message: str | None
    fields: dict[str, Any]


@dataclass(frozen=True, slots=True)
class LogAnalysis:
    """Bounded result of a log search."""

    records: tuple[LogRecord, ...]
    scanned_lines: int
    malformed_lines: int
    truncated: bool


def _safe_log_path(log_dir: Path, filename: str) -> Path:
    """Resolve a filename and prevent path traversal."""

    root = log_dir.resolve()
    path = (root / filename).resolve()

    if path.parent != root:
        raise LogToolError("log path must remain inside the configured log directory")

    if not path.is_file():
        raise LogToolError(f"log file does not exist: {filename}")

    return path


def list_log_files(log_dir: Path) -> tuple[str, ...]:
    """List authorized JSONL and log files."""

    if not log_dir.is_dir():
        raise LogToolError(f"log directory does not exist: {log_dir}")

    return tuple(
        sorted(
            path.name
            for path in log_dir.iterdir()
            if path.is_file() and path.suffix in {".log", ".jsonl"}
        )
    )


def inspect_log_sample(
    log_dir: Path,
    filename: str,
    *,
    max_lines: int = 20,
) -> tuple[str, ...]:
    """Return a bounded sample of raw log lines."""

    if max_lines < 1:
        raise LogToolError("max_lines must be at least 1")

    path = _safe_log_path(log_dir, filename)

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        return tuple(
            line.rstrip("\n")[:10_000]
            for _, line in zip(range(max_lines), handle)
        )


def _parse_record(
    path: Path,
    line_number: int,
    raw_line: str,
) -> LogRecord | None:
    """Parse one JSON log line."""

    try:
        payload = json.loads(raw_line)
    except json.JSONDecodeError:
        return None

    if not isinstance(payload, dict):
        return None

    timestamp = payload.get("@timestamp")
    severity = payload.get("severity")
    message = payload.get("message")

    return LogRecord(
        file=path.name,
        line_number=line_number,
        timestamp=str(timestamp) if timestamp is not None else None,
        severity=str(severity) if severity is not None else None,
        message=str(message) if message is not None else None,
        fields=payload,
    )


def analyze_log_events(
    log_dir: Path,
    filenames: list[str],
    *,
    search_terms: list[str] | None = None,
    max_records: int = 100,
    max_file_bytes: int = 5_000_000,
) -> LogAnalysis:
    """Search authorized JSONL logs using bounded substring matching."""

    if max_records < 1:
        raise LogToolError("max_records must be at least 1")

    terms = [term.casefold() for term in (search_terms or []) if term.strip()]
    records: list[LogRecord] = []
    scanned_lines = 0
    malformed_lines = 0
    truncated = False

    for filename in filenames:
        path = _safe_log_path(log_dir, filename)

        if path.stat().st_size > max_file_bytes:
            raise LogToolError(f"log file exceeds size limit: {filename}")

        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                scanned_lines += 1

                record = _parse_record(path, line_number, raw_line)
                if record is None:
                    malformed_lines += 1
                    continue

                searchable = json.dumps(
                    record.fields,
                    ensure_ascii=False,
                    sort_keys=True,
                ).casefold()

                if terms and not all(term in searchable for term in terms):
                    continue

                records.append(record)

                if len(records) >= max_records:
                    truncated = True
                    return LogAnalysis(
                        records=tuple(records),
                        scanned_lines=scanned_lines,
                        malformed_lines=malformed_lines,
                        truncated=truncated,
                    )

    return LogAnalysis(
        records=tuple(records),
        scanned_lines=scanned_lines,
        malformed_lines=malformed_lines,
        truncated=truncated,
    )


def retrieve_raw_evidence(
    log_dir: Path,
    filename: str,
    line_number: int,
) -> str:
    """Retrieve one bounded raw log line for evidence inspection."""

    if line_number < 1:
        raise LogToolError("line_number must be at least 1")

    path = _safe_log_path(log_dir, filename)

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for current_line, raw_line in enumerate(handle, start=1):
            if current_line == line_number:
                return raw_line.rstrip("\n")[:10_000]

    raise LogToolError(
        f"line {line_number} does not exist in {filename}"
    )
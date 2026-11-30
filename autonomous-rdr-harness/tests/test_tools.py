"""Offline tests for shared configuration."""

import importlib
import sqlite3
from pathlib import Path

import pytest

import config
from tools.database_tools import (
    DatabaseToolError,
    connect_readonly,
    describe_table,
    execute_readonly_query,
    list_tables,
)


def test_default_paths_are_inside_project() -> None:
    settings = config.load_settings()

    assert settings.rdr_db_path == config.PROJECT_ROOT / "data" / "rdr.db"
    assert settings.log_dir == config.PROJECT_ROOT / "data" / "logs"
    assert settings.artifact_dir == config.PROJECT_ROOT / "artifacts"


def test_relative_path_environment_values_are_project_relative(monkeypatch) -> None:
    monkeypatch.setenv("RDR_DB_PATH", "fixtures/rdr.db")

    settings = config.load_settings()

    assert settings.rdr_db_path == config.PROJECT_ROOT / "fixtures" / "rdr.db"


def test_invalid_limit_is_rejected(monkeypatch) -> None:
    monkeypatch.setenv("MAX_TOOL_CALLS", "0")

    with pytest.raises(ValueError, match="MAX_TOOL_CALLS"):
        config.load_settings()


def test_settings_instance_is_refreshable(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_MODEL", "test-model")

    reloaded = importlib.reload(config)

    assert reloaded.settings.model == "test-model"


@pytest.fixture
def readonly_db(tmp_path: Path) -> Path:
    path = tmp_path / "rdr.db"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE rdr_records (vin TEXT PRIMARY KEY, status TEXT);
        INSERT INTO rdr_records VALUES ('TEST-VIN-001', 'PENDING');
        INSERT INTO rdr_records VALUES ('TEST-VIN-002', 'COMPLETED');
        """
    )
    connection.close()
    return path


def test_database_discovery_and_bounded_query(readonly_db: Path) -> None:
    connection = connect_readonly(readonly_db)
    try:
        assert list_tables(connection) == ("rdr_records",)
        assert describe_table(connection, "rdr_records")[0]["name"] == "vin"
        result = execute_readonly_query(
            connection,
            "SELECT vin, status FROM rdr_records WHERE status = ?",
            ("PENDING",),
        )
        assert result.rows == ({"vin": "TEST-VIN-001", "status": "PENDING"},)
    finally:
        connection.close()


def test_database_rejects_writes_and_multiple_statements(readonly_db: Path) -> None:
    connection = connect_readonly(readonly_db)
    try:
        with pytest.raises(DatabaseToolError):
            execute_readonly_query(connection, "UPDATE rdr_records SET status = 'FAILED'")
        with pytest.raises(DatabaseToolError):
            execute_readonly_query(connection, "SELECT * FROM rdr_records; SELECT 1")
    finally:
        connection.close()

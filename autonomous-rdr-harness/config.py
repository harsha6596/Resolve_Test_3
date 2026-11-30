"""Central configuration for the autonomous RDR harness.

The module is intentionally dependency-light so path and limit validation can
run offline before the agent SDK is configured.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    """Read a positive integer environment variable with a safe default."""
    raw_value = os.getenv(name)
    if raw_value is None or not raw_value.strip():
        return default
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    """Read a boolean environment variable."""
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    normalized = raw_value.strip().casefold()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean")


def _env_path(name: str, default: Path) -> Path:
    """Resolve a path setting relative to the project root when needed."""
    configured = os.getenv(name)
    path = Path(configured) if configured else default
    return path if path.is_absolute() else PROJECT_ROOT / path


@dataclass(frozen=True, slots=True)
class Settings:
    """Validated runtime settings shared by the harness and its tools."""

    project_root: Path
    rdr_db_path: Path
    incidents_db_path: Path
    log_dir: Path
    knowledge_dir: Path
    layer1_knowledge_dir: Path
    artifact_dir: Path
    model: str | None
    layer1_model: str
    manager_model: str
    database_model: str
    logs_model: str
    browser_model: str
    docs_model: str
    vector_store_id: str | None
    layer1_vector_store_id: str | None
    layer2_vector_store_id: str | None
    vision_model: str | None
    app_url: str | None
    browser_email: str | None
    browser_password: str | None
    browser_headless: bool
    browser_channel: str | None
    browser_slow_mo_ms: int
    max_manager_turns: int
    max_specialist_turns: int
    max_investigation_rounds: int
    max_tool_calls: int
    investigation_timeout_seconds: int


def load_settings() -> Settings:
    """Load settings from environment variables using safe defaults."""
    return Settings(
        project_root=PROJECT_ROOT,
        rdr_db_path=_env_path("RDR_DB_PATH", PROJECT_ROOT / "data" / "rdr.db"),
        incidents_db_path=_env_path(
            "INCIDENTS_DB_PATH", PROJECT_ROOT / "data" / "incidents.db"
        ),
        log_dir=_env_path("LOG_DIR", PROJECT_ROOT / "data" / "logs"),
        knowledge_dir=_env_path(
            "KNOWLEDGE_DIR", PROJECT_ROOT / "data" / "knowledge"
        ),
        layer1_knowledge_dir=_env_path(
            "LAYER1_KNOWLEDGE_DIR", PROJECT_ROOT / "data" / "layer1_kb"
        ),
        artifact_dir=_env_path("ARTIFACT_DIR", PROJECT_ROOT / "artifacts"),
        model=os.getenv("OPENAI_MODEL") or None,
        layer1_model=os.getenv("OPENAI_LAYER1_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4.1-mini",
        manager_model=os.getenv("OPENAI_MANAGER_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4.1",
        database_model=os.getenv("OPENAI_DATABASE_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4.1-mini",
        logs_model=os.getenv("OPENAI_LOGS_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4.1-mini",
        browser_model=os.getenv("OPENAI_BROWSER_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4o",
        docs_model=os.getenv("OPENAI_DOCS_MODEL") or os.getenv("OPENAI_MODEL") or "gpt-4.1-mini",
        vector_store_id=os.getenv("OPENAI_VECTOR_STORE_ID") or None,
        layer1_vector_store_id=os.getenv("OPENAI_LAYER1_VECTOR_STORE_ID") or None,
        layer2_vector_store_id=(
            os.getenv("OPENAI_LAYER2_VECTOR_STORE_ID")
            or os.getenv("OPENAI_VECTOR_STORE_ID")
            or None
        ),
        vision_model=os.getenv("OPENAI_VISION_MODEL") or None,
        app_url=os.getenv("RDR_APP_URL") or "http://localhost:8765/web/",
        browser_email=os.getenv("RDR_BROWSER_EMAIL") or None,
        browser_password=os.getenv("RDR_BROWSER_PASSWORD") or None,
        browser_headless=_env_bool("BROWSER_HEADLESS", True),
        browser_channel=(os.getenv("BROWSER_CHANNEL") or None),
        browser_slow_mo_ms=_env_int("BROWSER_SLOW_MO_MS", 0, minimum=0),
        max_manager_turns=_env_int("MAX_MANAGER_TURNS", 15),
        max_specialist_turns=_env_int("MAX_SPECIALIST_TURNS", 5),
        max_investigation_rounds=_env_int("MAX_INVESTIGATION_ROUNDS", 3),
        max_tool_calls=_env_int("MAX_TOOL_CALLS", 20),
        investigation_timeout_seconds=_env_int(
            "INVESTIGATION_TIMEOUT_SECONDS", 120
        ),
    )


settings = load_settings()

"""Layer 2 manager agent and specialist registration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from agents import Agent

from config import settings
from skill_loader import load_skill
from schemas import RootCauseAnalysis
from specialists.browser_agent import browser_agent
from specialists.database_agent import database_agent
from specialists.docs_agent import docs_agent
from specialists.logs_agent import logs_agent


@dataclass
class InvestigationRuntime:
    """Shared runtime resources passed to manager and specialist tools."""

    database_path: Path
    log_directory: Path
    knowledge_directory: Path
    artifact_directory: Path
    app_url: str | None = None
    email: str | None = None
    password: str | None = None

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        """Return the configured browser origin, if one exists."""

        if not self.app_url:
            return ()
        parsed = urlparse(self.app_url)
        return (f"{parsed.scheme}://{parsed.netloc}",)


def create_runtime() -> InvestigationRuntime:
    """Build the shared runtime from validated application settings."""

    return InvestigationRuntime(
        database_path=settings.rdr_db_path,
        log_directory=settings.log_dir,
        knowledge_directory=settings.knowledge_dir,
        artifact_directory=settings.artifact_dir,
        app_url=settings.app_url,
        email=settings.browser_email,
        password=settings.browser_password,
    )


def create_manager_agent() -> Agent[InvestigationRuntime]:
    """Create the Layer 2 manager with specialist agents as tools."""

    return Agent[InvestigationRuntime](
        name="RDR L2 Investigation Manager",
        model=settings.manager_model,
        instructions=(
            "You are the manager for an evidence-driven RDR Layer 2 investigation.\n\n"
            + load_skill("incident-investigation")
        ),
        tools=[
            database_agent.as_tool(
                tool_name="investigate_database",
                tool_description="Inspect the read-only RDR business database.",
                max_turns=settings.max_specialist_turns,
            ),
            logs_agent.as_tool(
                tool_name="investigate_logs",
                tool_description="Discover and analyze authorized RDR logs.",
                max_turns=settings.max_specialist_turns,
            ),
            docs_agent.as_tool(
                tool_name="retrieve_documentation",
                tool_description="Retrieve relevant authorized RDR documentation.",
                max_turns=settings.max_specialist_turns,
            ),
            browser_agent.as_tool(
                tool_name="inspect_rdr_dashboard",
                tool_description="Inspect the authorized RDR dashboard in read-only mode.",
                max_turns=settings.max_specialist_turns,
                is_enabled=lambda context, _agent: bool(context.context.app_url),
            ),
        ],
        output_type=RootCauseAnalysis,
    )

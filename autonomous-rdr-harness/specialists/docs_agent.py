"""Documentation investigation specialist."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agents import Agent, RunContextWrapper, function_tool

from config import settings
from skill_loader import load_skill
from tools.retrieval_tools import (
    list_documents,
    retrieve_document,
    search_knowledge_rag,
)


@dataclass
class DocsAgentContext:
    """Runtime dependencies available to documentation tools."""

    knowledge_directory: Path


@function_tool
def discover_documents(
    context: RunContextWrapper[DocsAgentContext],
) -> list[str]:
    """List available local knowledge documents."""

    return list(list_documents(context.context.knowledge_directory))


@function_tool
def search_documents(
    context: RunContextWrapper[DocsAgentContext],
    search_terms: list[str],
    max_matches: int = 20,
) -> list[dict[str, Any]]:
    """Search authorized local documentation."""

    matches = search_knowledge_rag(search_terms, max_matches=max_matches)

    return [
        {
            "document": match.document,
            "line_start": match.line_start,
            "line_end": match.line_end,
            "excerpt": match.excerpt,
        }
        for match in matches
    ]


@function_tool
def read_document(
    context: RunContextWrapper[DocsAgentContext],
    filename: str,
    max_chars: int = 20_000,
) -> str:
    """Read a bounded authorized document."""

    return retrieve_document(
        context.context.knowledge_directory,
        filename,
        max_chars=max_chars,
    )


docs_agent = Agent[DocsAgentContext](
    name="RDR Documentation Specialist",
    model=settings.docs_model,
    instructions=load_skill("documentation-retrieval"),
    tools=[
        discover_documents,
        search_documents,
        read_document,
    ],
)


def create_docs_agent_context() -> DocsAgentContext:
    """Create the documentation specialist runtime context."""

    return DocsAgentContext(
        knowledge_directory=settings.knowledge_dir,
    )

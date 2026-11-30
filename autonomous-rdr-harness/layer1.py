"""Retrieval-first Layer 1 resolver."""

from __future__ import annotations

import json
from typing import Any

from agents import Agent, RunContextWrapper, Runner, function_tool, set_tracing_disabled

set_tracing_disabled(True)

from config import settings
from skill_loader import load_skill
from schemas import Incident, Layer1Result
from tools.retrieval_tools import search_layer1_knowledge


class Layer1Context(dict):
    """Runtime context for the Layer 1 retrieval tool."""


@function_tool
def search_approved_knowledge(
    context: RunContextWrapper[Layer1Context],
    query: str,
) -> list[dict[str, Any]]:
    """Search only the configured Layer 1 knowledge source."""

    matches = search_layer1_knowledge([query], max_matches=5)
    return [
        {
            "document": match.document,
            "line_start": match.line_start,
            "line_end": match.line_end,
            "excerpt": match.excerpt,
        }
        for match in matches
    ]


layer1_agent = Agent[Layer1Context](
    name="RDR Layer 1 Resolver",
    model=settings.layer1_model,
    instructions=(
        "You are the retrieval-first RDR Layer 1 resolver.\n\n"
        + load_skill("documentation-retrieval")
        + "\n\nResolve only when a retrieved procedure is clearly applicable. "
          "Do not investigate databases, logs, or the browser. "
          "Return resolved=false when evidence is missing, conflicting, or weak."
    ),
    tools=[search_approved_knowledge],
    output_type=Layer1Result,
)


async def resolve_layer1(incident: Incident) -> Layer1Result:
    """Attempt Layer 1 resolution before starting the L2 harness."""

    prompt = json.dumps(
        {
            "incident": incident.model_dump(mode="json"),
            "instruction": "Attempt a conservative retrieval-first resolution.",
        },
        indent=2,
    )
    try:
        result = await Runner.run(
            layer1_agent,
            prompt,
            context=Layer1Context(),
            max_turns=3,
        )
        return result.final_output
    except Exception as exc:
        return Layer1Result(
            resolved=False,
            summary="Layer 1 could not produce a safe retrieval-based answer.",
            recommended_action="Escalate to Layer 2 investigation.",
            escalation_reason=str(exc),
        )

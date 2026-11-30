"""CLI entry point for the autonomous RDR harness."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

from harness import run_incident
from schemas import Incident


def _parse_incident_block(text: str, incident_id: str) -> Incident:
    """Parse one incident block from the supplied RDR incident text file."""

    match = re.search(
        rf"(?ms)^{re.escape(incident_id)}[ \t]+—[ \t]+(?P<title>[^\n]+)\n"
        rf"={{10,}}\n(?P<body>.*?)(?=\n={{10,}}\n|\Z)",
        text,
    )
    if match is None:
        raise ValueError(f"incident not found: {incident_id}")
    block = match.group("body")

    def value(label: str) -> str | None:
        match = re.search(rf"^{re.escape(label)}:\s*(.+)$", block, re.MULTILINE)
        return match.group(1).strip() if match else None

    description_match = re.search(
        r"Incident Description:\s*\n(.*?)(?=\n\s*Support Request:)",
        block,
        re.DOTALL,
    )
    request_match = re.search(r"Support Request:\s*\n(.*?)(?=\Z)", block, re.DOTALL)
    date_value = value("Incident Date")

    return Incident(
        incident_id=incident_id,
        title=match.group("title").strip(),
        application=value("Application") or "RDR",
        vin=value("VIN"),
        dealer_id=value("Dealer ID"),
        submission_id=value("Submission ID"),
        rdr_id=value("RDR ID"),
        reported_status=value("Reported Status"),
        incident_date=(
            datetime.strptime(date_value, "%B %d, %Y").date()
            if date_value
            else None
        ),
        description=(description_match.group(1).strip() if description_match else ""),
        support_request=(request_match.group(1).strip() if request_match else ""),
    )


def load_incident(path: Path, incident_id: str) -> Incident:
    """Load an incident from JSON or the supplied text ticket file."""

    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        payload = json.loads(text)
        return Incident.model_validate(payload)
    return _parse_incident_block(text, incident_id)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run an RDR Layer 2 investigation")
    parser.add_argument("--incident", type=Path, required=True)
    parser.add_argument("--incident-id", required=True)
    args = parser.parse_args()

    incident = load_incident(args.incident, args.incident_id)
    report = __import__("asyncio").run(run_incident(incident))
    print(report.model_dump_json(indent=2))
    return 0 if report.diagnosis_status != "failed" else 1


if __name__ == "__main__":
    raise SystemExit(main())


if __name__ == "__main__":
    raise SystemExit("Harness entry point not implemented yet")

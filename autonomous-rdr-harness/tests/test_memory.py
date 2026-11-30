from types import SimpleNamespace

import memory
from schemas import AgentFinding, Incident


def test_memory_isolated_by_incident(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(memory, "settings", SimpleNamespace(incidents_db_path=tmp_path / "memory.db"))
    first = memory.create_context(
        Incident(incident_id="INC-A", title="A", description="", support_request=""), "run-a"
    )
    second = memory.create_context(
        Incident(incident_id="INC-B", title="B", description="", support_request=""), "run-b"
    )
    memory.add_finding(first, AgentFinding(
        specialist="database", status="findings", summary="record found", evidence_ids=["EV-1"]
    ))

    assert len(memory.load_context("INC-A").findings) == 1
    assert memory.load_context("INC-B").findings == []
    assert second.run_id == "run-b"

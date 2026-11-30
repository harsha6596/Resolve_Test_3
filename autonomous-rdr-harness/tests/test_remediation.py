"""Tests for HITL data-change policy and request parsing."""

from remediation import list_change_requests


def test_data_change_requests_are_loaded_and_policy_classified() -> None:
    requests = list_change_requests()

    assert len(requests) == 12
    assert [item.request_id for item in requests if item.policy_status == "eligible"] == [
        "DCR-001",
        "DCR-002",
        "DCR-003",
        "DCR-009",
        "DCR-011",
    ]


def test_lifecycle_and_identity_changes_are_blocked() -> None:
    requests = {item.request_id: item for item in list_change_requests()}

    for request_id in ("DCR-004", "DCR-005", "DCR-006", "DCR-007", "DCR-008", "DCR-010", "DCR-012"):
        assert requests[request_id].policy_status == "blocked"

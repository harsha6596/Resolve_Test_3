from remediation import change_request_as_incident, validate_change_request_targets


def test_all_data_change_targets_are_seeded() -> None:
    assert validate_change_request_targets() == []


def test_data_change_request_can_enter_investigation_flow() -> None:
    incident = change_request_as_incident("DCR-001")
    assert incident.incident_id == "DCR-001"
    assert incident.vin == "4T1R11AK1TA900104"

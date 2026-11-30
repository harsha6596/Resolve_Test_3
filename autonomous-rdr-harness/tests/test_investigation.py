"""Offline investigation tests using the supplied synthetic RDR data."""

from pathlib import Path

from main import load_incident
from tools.database_tools import connect_readonly, execute_readonly_query
from tools.log_tools import analyze_log_events


PROJECT_ROOT = Path(__file__).resolve().parents[1]
INCIDENT_FILE = PROJECT_ROOT.parent / "RDR_incidents.txt"
LOG_DIR = PROJECT_ROOT / "data" / "logs"
DATABASE_FILE = PROJECT_ROOT / "data" / "rdr.db"


def test_all_incident_tickets_parse() -> None:
    """Every supplied ticket should produce a valid Incident model."""

    for number in range(1, 13):
        incident = load_incident(INCIDENT_FILE, f"INC-{number:03d}")
        assert incident.incident_id == f"INC-{number:03d}"
        assert incident.description
        assert incident.support_request


def test_log_backed_incidents_have_correlated_events() -> None:
    """The three primary incidents should match their correlation IDs."""

    cases = (
        ("demo1_internal_it_failure_unmasked.log", "CORR-RDR-IT-7A21E4C9"),
        ("demo2_dealer_input_mistake_unmasked.log", "CORR-RDR-INPUT-9D02A71E"),
        ("demo3_upstream_dependency_failure_unmasked.log", "CORR-RDR-UP-67F0B19A"),
    )

    for filename, correlation_id in cases:
        result = analyze_log_events(
            LOG_DIR,
            [filename],
            search_terms=[correlation_id],
        )
        assert result.records
        assert result.malformed_lines == 0


def test_dashboard_only_incident_has_no_matching_supplied_log() -> None:
    """INC-007 is not allowed to inherit evidence from another scenario."""

    incident = load_incident(INCIDENT_FILE, "INC-007")
    assert incident.vin == "4T1R11AK5TA900106"

    result = analyze_log_events(
        LOG_DIR,
        ["demo1_internal_it_failure_unmasked.log"],
        search_terms=[incident.vin],
    )
    assert not result.records


def test_database_record_matches_incident_001() -> None:
    """The read-only business database contains the expected primary record."""

    incident = load_incident(INCIDENT_FILE, "INC-001")
    connection = connect_readonly(DATABASE_FILE)
    try:
        result = execute_readonly_query(
            connection,
            """
            SELECT vin, submission_id, rdr_id, status, transaction_state
            FROM rdr_records
            WHERE vin = ? AND submission_id = ?
            """,
            (incident.vin, incident.submission_id),
        )
    finally:
        connection.close()

    assert len(result.rows) == 1
    assert result.rows[0]["status"] == "PENDING"
    assert result.rows[0]["transaction_state"] == "PENDING"

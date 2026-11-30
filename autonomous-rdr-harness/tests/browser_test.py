"""Independent browser test for the local RDR dashboard."""

from __future__ import annotations

import os
import asyncio
from pathlib import Path

from tools.browser_tools import (
    inspect_page,
    login_and_search_dashboard,
)


BASE_URL = os.getenv("RDR_TEST_URL", "http://localhost:8765/web/")
ALLOWED_ORIGINS = ("http://localhost:8765",)
TEST_EMAIL = os.getenv("RDR_BROWSER_EMAIL", "support@rdr.company.com")
TEST_PASSWORD = os.getenv("RDR_BROWSER_PASSWORD", "RDR-Support-2026!")
TEST_VIN = os.getenv("RDR_TEST_VIN", "4T1R11AK6TA900101")
HEADLESS = os.getenv("BROWSER_TEST_HEADLESS", "false").casefold() in {
    "1",
    "true",
    "yes",
    "on",
}
SLOW_MO_MS = int(os.getenv("BROWSER_TEST_SLOW_MO_MS", "500"))
STEP_DELAY_MS = int(os.getenv("BROWSER_TEST_STEP_DELAY_MS", "1500"))


async def _run_browser_flow(output_path: Path) -> None:
    """Verify login, VIN search, dashboard data, and screenshot capture."""

    login_page = await inspect_page(BASE_URL, ALLOWED_ORIGINS)
    assert "RDR Support Console" in login_page["text"]

    result = await login_and_search_dashboard(
        BASE_URL,
        ALLOWED_ORIGINS,
        TEST_EMAIL,
        TEST_PASSWORD,
        TEST_VIN,
        output_path,
        headless=HEADLESS,
        slow_mo_ms=SLOW_MO_MS,
        step_delay_ms=STEP_DELAY_MS,
    )
    assert "RDR Transactions" in result["text"]
    assert TEST_VIN in result["text"]
    assert result["status_filter"] == ""
    assert Path(result["screenshot"]).is_file()


def test_rdr_dashboard_browser_flow() -> None:
    """Run the async browser flow without requiring a pytest plugin."""

    project_root = Path(__file__).resolve().parents[1]
    output_path = project_root / "artifacts" / "screenshots" / "browser-test-final.png"
    asyncio.run(_run_browser_flow(output_path))

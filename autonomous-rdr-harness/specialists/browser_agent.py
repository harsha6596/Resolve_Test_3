"""Browser specialist for read-only inspection of the local RDR dashboard."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

from agents import Agent, RunContextWrapper, function_tool

from config import settings
from skill_loader import load_skill
from tools.browser_tools import (
    capture_screenshot,
    inspect_authenticated_page,
    inspect_page,
    login_and_search_dashboard,
)


@dataclass
class BrowserAgentContext:
    """Runtime dependencies available to browser tools."""

    app_url: str
    artifact_directory: Path
    email: str | None = None
    password: str | None = None

    @property
    def allowed_origins(self) -> tuple[str, ...]:
        parsed = urlparse(self.app_url)
        return (f"{parsed.scheme}://{parsed.netloc}",)


@function_tool
async def inspect_dashboard(
    context: RunContextWrapper[BrowserAgentContext],
    path: str = "",
) -> dict[str, str]:
    """Inspect a read-only dashboard page on the configured origin."""

    url = urljoin(context.context.app_url, path)
    return await inspect_page(
        url,
        context.context.allowed_origins,
        browser_channel=settings.browser_channel,
    )


@function_tool
async def capture_dashboard_screenshot(
    context: RunContextWrapper[BrowserAgentContext],
    filename: str = "dashboard.png",
) -> str:
    """Capture a dashboard screenshot under the configured artifact directory."""

    safe_name = Path(filename).name
    output_path = context.context.artifact_directory / "screenshots" / safe_name

    return await capture_screenshot(
        context.context.app_url,
        context.context.allowed_origins,
        output_path,
        browser_channel=settings.browser_channel,
    )


@function_tool
async def inspect_authenticated_dashboard(
    context: RunContextWrapper[BrowserAgentContext],
    path: str = "",
) -> dict[str, str]:
    """Log in with configured local credentials and inspect the dashboard."""

    if not context.context.email or not context.context.password:
        return {"status": "unavailable", "reason": "browser credentials are not configured"}

    url = urljoin(context.context.app_url, path)
    return await inspect_authenticated_page(
        url,
        context.context.allowed_origins,
        context.context.email,
        context.context.password,
        browser_channel=settings.browser_channel,
    )


@function_tool
async def search_dashboard_by_vin(
    context: RunContextWrapper[BrowserAgentContext],
    vin: str,
) -> dict[str, str]:
    """Log in and perform a read-only VIN search in the dashboard."""

    if not context.context.email or not context.context.password:
        return {"status": "unavailable", "reason": "browser credentials are not configured"}

    screenshot_path = (
        context.context.artifact_directory
        / "screenshots"
        / f"browser-search-{vin}.png"
    )

    return await login_and_search_dashboard(
        context.context.app_url,
        context.context.allowed_origins,
        context.context.email,
        context.context.password,
        vin,
        screenshot_path,
        headless=settings.browser_headless,
        slow_mo_ms=settings.browser_slow_mo_ms,
        browser_channel=settings.browser_channel,
    )


browser_agent = Agent[BrowserAgentContext](
    name="RDR Browser Specialist",
    model=settings.browser_model,
    instructions=load_skill("browser-investigation"),
    tools=[
        inspect_dashboard,
        inspect_authenticated_dashboard,
        search_dashboard_by_vin,
        capture_dashboard_screenshot,
    ],
)


def create_browser_agent_context() -> BrowserAgentContext:
    """Create browser specialist runtime context."""

    if not settings.app_url:
        raise RuntimeError("RDR_APP_URL is not configured")

    return BrowserAgentContext(
        app_url=settings.app_url,
        artifact_directory=settings.artifact_dir,
        email=settings.browser_email,
        password=settings.browser_password,
    )

"""Read-only browser inspection tools for the RDR UI."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright


class BrowserToolError(RuntimeError):
    """Raised when browser access is invalid or unavailable."""


def _browser_launch_options(channel: str | None = None) -> dict:
    """Return validated Playwright launch options for Chromium or Edge."""

    if channel not in {None, "chromium", "msedge", "chrome"}:
        raise BrowserToolError(
            "browser channel must be omitted, 'chromium', 'msedge', or 'chrome'"
        )
    return {} if channel in {None, "chromium"} else {"channel": channel}


def _validate_url(url: str, allowed_origins: tuple[str, ...]) -> None:
    """Ensure navigation stays within configured origins."""

    parsed = urlparse(url)

    if parsed.scheme not in {"http", "https"}:
        raise BrowserToolError("only HTTP and HTTPS URLs are allowed")

    origin = f"{parsed.scheme}://{parsed.netloc}"

    if origin not in allowed_origins:
        raise BrowserToolError(
            f"URL origin is not authorized: {origin}"
        )


async def inspect_page(
    url: str,
    allowed_origins: tuple[str, ...],
    *,
    timeout_ms: int = 10_000,
    max_text_length: int = 20_000,
    browser_channel: str | None = None,
) -> dict[str, str]:
    """Inspect one authorized page without modifying it."""

    _validate_url(url, allowed_origins)

    if timeout_ms < 1:
        raise BrowserToolError("timeout_ms must be positive")

    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=True, **_browser_launch_options(browser_channel)
            )

            try:
                page = await browser.new_page()
                await page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=timeout_ms,
                )

                text = await page.locator("body").inner_text(
                    timeout=timeout_ms
                )

                return {
                    "url": page.url,
                    "title": await page.title(),
                    "text": text[:max_text_length],
                }
            finally:
                await browser.close()

    except PlaywrightTimeoutError as exc:
        raise BrowserToolError(
            f"browser operation timed out: {url}"
        ) from exc
    except Exception as exc:
        raise BrowserToolError(
            f"browser inspection failed: {url}"
        ) from exc


async def capture_screenshot(
    url: str,
    allowed_origins: tuple[str, ...],
    output_path: Path,
    *,
    timeout_ms: int = 10_000,
    browser_channel: str | None = None,
) -> str:
    """Capture a screenshot from an authorized page."""

    _validate_url(url, allowed_origins)

    output_path = output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=True, **_browser_launch_options(browser_channel)
            )

            try:
                page = await browser.new_page()
                await page.goto(
                    url,
                    wait_until="domcontentloaded",
                    timeout=timeout_ms,
                )
                await page.screenshot(
                    path=str(output_path),
                    full_page=True,
                )
            finally:
                await browser.close()

    except PlaywrightTimeoutError as exc:
        raise BrowserToolError(
            f"browser screenshot timed out: {url}"
        ) from exc
    except Exception as exc:
        raise BrowserToolError(
            f"browser screenshot failed: {url}"
        ) from exc

    return str(output_path)


async def inspect_authenticated_page(
    url: str,
    allowed_origins: tuple[str, ...],
    email: str,
    password: str,
    *,
    timeout_ms: int = 10_000,
    max_text_length: int = 20_000,
    browser_channel: str | None = None,
) -> dict[str, str]:
    """Log in with supplied local credentials and inspect the resulting page."""

    _validate_url(url, allowed_origins)

    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=True, **_browser_launch_options(browser_channel)
            )
            try:
                page = await browser.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                await page.locator("#email").fill(email)
                await page.locator("#password").fill(password)
                await page.locator("#login-form").evaluate(
                    "form => form.requestSubmit()"
                )
                await page.locator(".topbar").wait_for(timeout=timeout_ms)
                return {
                    "url": page.url,
                    "title": await page.title(),
                    "text": (await page.locator("body").inner_text())[:max_text_length],
                }
            finally:
                await browser.close()
    except PlaywrightTimeoutError as exc:
        raise BrowserToolError(f"authenticated browser operation timed out: {url}") from exc
    except Exception as exc:
        raise BrowserToolError(f"authenticated browser inspection failed: {url}") from exc


async def login_and_search_dashboard(
    url: str,
    allowed_origins: tuple[str, ...],
    email: str,
    password: str,
    vin: str,
    screenshot_path: Path,
    *,
    headless: bool = True,
    slow_mo_ms: int = 0,
    step_delay_ms: int = 0,
    timeout_ms: int = 10_000,
    browser_channel: str | None = None,
) -> dict[str, str]:
    """Open the dashboard, log in, search by VIN, and capture the result."""

    _validate_url(url, allowed_origins)

    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=headless,
                slow_mo=slow_mo_ms,
                **_browser_launch_options(browser_channel),
            )
            try:
                page = await browser.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                await page.locator("#email").fill(email)
                await page.locator("#password").fill(password)
                await page.locator("#login-form").evaluate("form => form.requestSubmit()")
                await page.locator(".topbar").wait_for(timeout=timeout_ms)
                if step_delay_ms:
                    await page.wait_for_timeout(step_delay_ms)

                grid = page.locator("section.card")
                await grid.scroll_into_view_if_needed()
                await grid.focus()
                if step_delay_ms:
                    await page.wait_for_timeout(step_delay_ms)

                vin_filter = page.locator("#filter-vin")
                await vin_filter.click()
                await vin_filter.fill(vin)
                if step_delay_ms:
                    await page.wait_for_timeout(step_delay_ms)

                await page.locator("#filters").evaluate("form => form.requestSubmit()")
                await page.locator("#result-count").wait_for(timeout=timeout_ms)
                if step_delay_ms:
                    await page.wait_for_timeout(step_delay_ms)

                screenshot_path = screenshot_path.resolve()
                screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                await page.screenshot(path=str(screenshot_path), full_page=True)

                return {
                    "url": page.url,
                    "title": await page.title(),
                    "result_count": await page.locator("#result-count").inner_text(),
                    "status_filter": await page.locator("#filter-status").input_value(),
                    "text": (await page.locator("body").inner_text())[:20_000],
                    "screenshot": str(screenshot_path),
                }
            finally:
                await browser.close()
    except PlaywrightTimeoutError as exc:
        raise BrowserToolError(f"dashboard search timed out: {url}") from exc
    except Exception as exc:
        raise BrowserToolError(f"dashboard search failed: {url}") from exc

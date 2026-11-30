"""Start the local RDR dashboard and Layer 2 Streamlit UI.

Run from this directory with:

    python start_local.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


HARNESS_ROOT = Path(__file__).resolve().parent
REPO_ROOT = HARNESS_ROOT.parent
RDR_PORT = int(os.getenv("RDR_PORT", "8765"))
UI_PORT = int(os.getenv("UI_PORT", "8501"))


def load_local_environment() -> None:
    """Load the repository .env file when python-dotenv is installed."""

    try:
        from dotenv import load_dotenv
    except ImportError:
        return

    load_dotenv(REPO_ROOT / ".env")


def create_dashboard_fixture() -> tempfile.TemporaryDirectory[str]:
    """Create a temporary directory containing only safe dashboard assets."""

    fixture = tempfile.TemporaryDirectory(prefix="rdr-local-flow-")
    root = Path(fixture.name)
    web_dir = root / "web"
    grid_dir = root / "autonomous-rdr-harness" / "data" / "grid_data"
    web_dir.mkdir(parents=True)
    grid_dir.mkdir(parents=True)

    for filename in ("index.html", "app.js", "styles.css"):
        shutil.copy2(REPO_ROOT / "web" / filename, web_dir / filename)

    shutil.copy2(
        HARNESS_ROOT / "data" / "grid_data" / "rdr_grid_static_data.json",
        grid_dir / "rdr_grid_static_data.json",
    )
    return fixture


def wait_for_dashboard() -> None:
    """Wait briefly until the static dashboard server responds."""

    url = f"http://127.0.0.1:{RDR_PORT}/web/"
    for _ in range(30):
        try:
            with urllib.request.urlopen(url, timeout=1):
                return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"RDR dashboard did not start at {url}")


def terminate(process: subprocess.Popen[object] | None) -> None:
    """Stop a child process if it is still running."""

    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def main() -> int:
    """Start both local services until interrupted."""

    load_local_environment()
    sys.path.insert(0, str(HARNESS_ROOT))
    from remediation import clear_harness_history, validate_change_request_targets

    clear_harness_history()
    print("Cleared previous prototype investigation and approval history")
    seed_problems = validate_change_request_targets()
    if seed_problems:
        raise RuntimeError("DCR database seed validation failed: " + "; ".join(seed_problems))
    print("Validated all sample data-change request records in data/rdr.db")
    if os.getenv("OPENAI_LAYER1_VECTOR_STORE_ID") or os.getenv("OPENAI_LAYER2_VECTOR_STORE_ID"):
        from tools.retrieval_tools import ingest_configured_knowledge

        print("Ingesting configured RDR knowledge into Vector Stores...")
        ingestion = ingest_configured_knowledge()
        print(
            f"Layer 1 files: {len(ingestion['layer1'])}; "
            f"Layer 2 files: {len(ingestion['layer2'])}"
        )
    fixture = create_dashboard_fixture()
    dashboard_process: subprocess.Popen[object] | None = None
    streamlit_process: subprocess.Popen[object] | None = None

    environment = os.environ.copy()
    environment.setdefault("RDR_APP_URL", f"http://localhost:{RDR_PORT}/web/")
    environment.setdefault("RDR_BROWSER_EMAIL", "support@rdr.company.com")
    environment.setdefault("RDR_BROWSER_PASSWORD", "RDR-Support-2026!")
    environment.setdefault("BROWSER_HEADLESS", "false")
    environment.setdefault("BROWSER_SLOW_MO_MS", "700")
    environment["PYTHONPATH"] = f"{HARNESS_ROOT}{os.pathsep}{environment.get('PYTHONPATH', '')}"

    try:
        dashboard_process = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(RDR_PORT), "--bind", "127.0.0.1"],
            cwd=fixture.name,
            env=environment,
        )
        wait_for_dashboard()

        print(f"RDR dashboard: http://localhost:{RDR_PORT}/web/")
        print(f"Streamlit UI:   http://localhost:{UI_PORT}")
        print("Press Ctrl+C to stop both services.")

        streamlit_process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                "streamlit_app.py",
                "--server.address",
                "127.0.0.1",
                "--server.port",
                str(UI_PORT),
            ],
            cwd=HARNESS_ROOT,
            env=environment,
        )
        return streamlit_process.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        terminate(streamlit_process)
        terminate(dashboard_process)
        clear_harness_history()
        print("Cleared prototype investigation and approval history; preserved data/rdr.db")
        fixture.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())

"""File logging for diagnosing local harness runs."""

from __future__ import annotations

import logging

from config import settings


def get_runtime_logger() -> logging.Logger:
    logger = logging.getLogger("rdr_harness.runtime")
    if logger.handlers:
        return logger

    log_path = settings.artifact_dir / "harness_runtime.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger

"""Secure, allowlisted runtime loading of investigation skills."""

from __future__ import annotations

import hashlib
from pathlib import Path

from config import settings

SKILL_REGISTRY = {
    "incident-investigation": "incident-investigation/SKILL.md",
    "browser-investigation": "browser-investigation/SKILL.md",
    "database-investigation": "database-investigation/SKILL.md",
    "log-investigation": "log-investigation/SKILL.md",
    "documentation-retrieval": "documentation-retrieval/SKILL.md",
}


def load_skill(name: str) -> str:
    """Load one trusted skill body and reject invalid or escaping paths."""

    relative = SKILL_REGISTRY.get(name)
    if relative is None:
        raise ValueError(f"skill is not allowlisted: {name}")
    root = Path(settings.project_root, "skills").resolve()
    path = (root / relative).resolve()
    if path.parent.parent != root or not path.is_file() or path.is_symlink():
        raise ValueError(f"skill path is invalid: {name}")
    if path.stat().st_size > 100_000:
        raise ValueError(f"skill is too large: {name}")
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---") or "name:" not in text.split("---", 2)[1]:
        raise ValueError(f"skill metadata is invalid: {name}")
    body = text.split("---", 2)[-1].strip()
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return f"Trusted runtime skill: {name} (sha256:{digest})\n\n{body}"

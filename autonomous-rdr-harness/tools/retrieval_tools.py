"""Safe local documentation retrieval tools."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from config import settings

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover - exercised when dependencies are absent
    PdfReader = None


class RetrievalToolError(RuntimeError):
    """Raised when a retrieval operation is invalid."""


@dataclass(frozen=True, slots=True)
class DocumentMatch:
    """A bounded documentation search result."""

    document: str
    line_start: int
    line_end: int
    excerpt: str


SUPPORTED_EXTENSIONS = {".md", ".txt", ".yaml", ".yml", ".pdf"}


def _safe_document_path(knowledge_dir: Path, filename: str) -> Path:
    """Resolve a document path without allowing traversal."""

    root = knowledge_dir.resolve()
    path = (root / filename).resolve()

    if path.parent != root:
        raise RetrievalToolError(
            "document path must remain inside the knowledge directory"
        )

    if not path.is_file():
        raise RetrievalToolError(f"document does not exist: {filename}")

    return path


def list_documents(knowledge_dir: Path) -> tuple[str, ...]:
    """List supported local knowledge documents."""

    if not knowledge_dir.is_dir():
        return ()

    return tuple(
        sorted(
            path.name
            for path in knowledge_dir.iterdir()
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
        )
    )


def _read_document_lines(path: Path) -> list[str]:
    """Extract bounded text lines from a supported document."""

    if path.suffix.lower() == ".pdf":
        if PdfReader is None:
            raise RetrievalToolError(
                "PDF retrieval requires the pypdf dependency"
            )

        try:
            reader = PdfReader(str(path))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception as exc:
            raise RetrievalToolError(
                f"unable to extract PDF text: {path.name}"
            ) from exc

        return text.splitlines()

    return path.read_text(
        encoding="utf-8",
        errors="replace",
    ).splitlines()


def search_knowledge(
    knowledge_dir: Path,
    search_terms: list[str],
    *,
    max_matches: int = 20,
    context_lines: int = 2,
) -> tuple[DocumentMatch, ...]:
    """Search local documents using bounded case-insensitive matching."""

    if not search_terms:
        raise RetrievalToolError("at least one search term is required")

    if max_matches < 1:
        raise RetrievalToolError("max_matches must be at least 1")

    terms = [
        term.casefold().strip()
        for term in search_terms
        if term.strip()
    ]

    matches: list[DocumentMatch] = []

    for filename in list_documents(knowledge_dir):
        path = _safe_document_path(knowledge_dir, filename)
        lines = _read_document_lines(path)

        for index, line in enumerate(lines):
            searchable = line.casefold()

            if not all(term in searchable for term in terms):
                continue

            start = max(0, index - context_lines)
            end = min(len(lines), index + context_lines + 1)

            matches.append(
                DocumentMatch(
                    document=filename,
                    line_start=start + 1,
                    line_end=end,
                    excerpt="\n".join(lines[start:end])[:8_000],
                )
            )

            if len(matches) >= max_matches:
                return tuple(matches)

    return tuple(matches)


def retrieve_document(
    knowledge_dir: Path,
    filename: str,
    *,
    max_chars: int = 20_000,
) -> str:
    """Retrieve a bounded document for inspection."""

    if max_chars < 1:
        raise RetrievalToolError("max_chars must be at least 1")

    path = _safe_document_path(knowledge_dir, filename)

    return "\n".join(_read_document_lines(path))[:max_chars]


def _search_vector_store(
    search_terms: list[str],
    *,
    vector_store_id: str,
    max_matches: int,
) -> tuple[DocumentMatch, ...]:
    """Search the configured OpenAI Vector Store."""

    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RetrievalToolError(
            "Vector Store retrieval requires the openai dependency"
        ) from exc

    query = " ".join(term.strip() for term in search_terms if term.strip())
    if not query:
        raise RetrievalToolError("at least one search term is required")

    try:
        client = OpenAI()
        response = client.vector_stores.search(
            vector_store_id,
            query=query,
            max_num_results=max_matches,
        )
    except Exception as exc:
        raise RetrievalToolError(f"Vector Store search failed: {exc}") from exc

    matches: list[DocumentMatch] = []
    for item in response.data:
        payload = item.model_dump() if hasattr(item, "model_dump") else item
        filename = payload.get("filename") or payload.get("file_id") or "unknown"
        contents = payload.get("content") or []
        excerpt = "\n".join(
            part.get("text", "")
            for part in contents
            if isinstance(part, dict) and part.get("type") == "text"
        )
        matches.append(
            DocumentMatch(
                document=str(filename),
                line_start=0,
                line_end=0,
                excerpt=excerpt[:8_000],
            )
        )
    return tuple(matches)


def search_knowledge_rag(
    search_terms: list[str],
    *,
    max_matches: int = 5,
) -> tuple[DocumentMatch, ...]:
    """Search Vector Store when configured, otherwise use local retrieval."""

    vector_store_id = settings.layer2_vector_store_id
    if vector_store_id:
        return _search_vector_store(
            search_terms,
            vector_store_id=vector_store_id,
            max_matches=max_matches,
        )
    return search_knowledge(
        settings.layer1_knowledge_dir,
        search_terms,
        max_matches=max_matches,
    )


def search_layer1_knowledge(
    search_terms: list[str],
    *,
    max_matches: int = 5,
) -> tuple[DocumentMatch, ...]:
    """Search the dedicated Layer 1 Vector Store, with local fallback."""

    if settings.layer1_vector_store_id:
        return _search_vector_store(
            search_terms,
            vector_store_id=settings.layer1_vector_store_id,
            max_matches=max_matches,
        )
    return search_knowledge(
        settings.knowledge_dir,
        search_terms,
        max_matches=max_matches,
    )


def ingest_knowledge_documents(
    knowledge_dir: Path,
    vector_store_id: str,
) -> list[str]:
    """Explicitly upload local knowledge files to a Vector Store.

    This is an operator action and is never called during an investigation.
    """

    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RetrievalToolError(
            "Vector Store ingestion requires the openai dependency"
        ) from exc

    client = OpenAI()
    uploaded_ids: list[str] = []

    for filename in list_documents(knowledge_dir):
        path = _safe_document_path(knowledge_dir, filename)
        with path.open("rb") as handle:
            uploaded = client.files.create(file=handle, purpose="assistants")
        client.vector_stores.files.create(
            vector_store_id,
            file_id=uploaded.id,
            attributes={"filename": filename, "source": "rdr-knowledge"},
        )
        uploaded_ids.append(uploaded.id)

    return uploaded_ids


def ingest_configured_knowledge() -> dict[str, list[str]]:
    """Ingest configured Layer 1 and Layer 2 knowledge stores."""

    results: dict[str, list[str]] = {"layer1": [], "layer2": []}
    if settings.layer1_vector_store_id:
        results["layer1"] = ingest_knowledge_documents(
            settings.layer1_knowledge_dir,
            settings.layer1_vector_store_id,
        )
    if settings.layer2_vector_store_id:
        results["layer2"] = ingest_knowledge_documents(
            settings.knowledge_dir,
            settings.layer2_vector_store_id,
        )
    return results

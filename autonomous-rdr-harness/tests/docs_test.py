"""Offline tests for the RDR documentation retrieval layer."""

from pathlib import Path

import pytest

from tools.retrieval_tools import (
    RetrievalToolError,
    list_documents,
    retrieve_document,
    search_knowledge,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE_DIR = PROJECT_ROOT / "data" / "knowledge"


def test_all_rdr_knowledge_pdfs_are_discovered() -> None:
    documents = list_documents(KNOWLEDGE_DIR)

    assert len(documents) == 5
    assert all(document.endswith(".pdf") for document in documents)


@pytest.mark.parametrize(
    "term, expected_document",
    [
        ("PENDING", "02_RDR_Status_Validation_and_Error_Catalog.pdf"),
        ("Vehicle Master", "01_RDR_Architecture_and_Investigation_Guide.pdf"),
        ("validation", "01_RDR_Architecture_and_Investigation_Guide.pdf"),
    ],
)
def test_search_returns_relevant_pdf_excerpt(
    term: str,
    expected_document: str,
) -> None:
    matches = search_knowledge(
        KNOWLEDGE_DIR,
        [term],
        max_matches=5,
    )

    assert matches
    assert any(match.document == expected_document for match in matches)
    assert all(match.excerpt for match in matches)


def test_document_retrieval_is_bounded() -> None:
    document = retrieve_document(
        KNOWLEDGE_DIR,
        "03_Runbook_Internal_RDR_Worker_Failure.pdf",
        max_chars=500,
    )

    assert len(document) <= 500
    assert document


def test_document_path_traversal_is_rejected() -> None:
    with pytest.raises(RetrievalToolError):
        retrieve_document(KNOWLEDGE_DIR, "../rdr.db")

# Layer 1 knowledge base

Put the PDF documents directly in this folder. Subfolders are optional. If you use one, its name becomes the category shown in citations. Files placed directly here are filed under `general`.

Supported formats: `.pdf`, `.md`, `.txt`. Files named `README.md` are skipped.

Ingest (rebuilds the whole index, run from the repo root):

    python -m app.layer1_rag.retriever

# Repository Guidelines

## Project Structure

The repository is a Python investigation harness. Core orchestration belongs in
`main.py`, `orchestrator.py`, and `harness.py`; shared configuration and data
contracts belong in `config.py` and `schemas.py`. Specialist agents live under
`specialists/`, reusable integrations under `tools/`, and fixtures or local
knowledge under `data/`. Tests belong in `tests/`. Generated screenshots,
evidence, and reports belong in the matching `artifacts/` subdirectories.

## Development Commands

Create an isolated environment and install dependencies with:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Run the application with `python main.py`. Run the test suite with
`python -m pytest`; add `-q` for compact output. Keep dependencies pinned in
`requirements.txt` as they are introduced.

## Coding Style

Use Python 3, four-space indentation, type hints for public functions, and
small single-purpose modules. Use `snake_case` for files, functions, and
variables; `PascalCase` for classes; and uppercase `CONSTANT_CASE` for module
constants. Add docstrings to public classes and functions. Format and lint
with the project-standard tools once they are added to the dependency list.

## Testing Guidelines

Use pytest. Name files `test_*.py` and test functions `test_<behavior>`. Keep
tool-level tests in `tests/test_tools.py` and end-to-end investigation tests in
`tests/test_investigation.py`. Tests should use isolated fixtures and must not
modify committed databases or external services.

## Security and Configuration

Never commit `.env`, API keys, or sensitive incident data. Copy `.env.example`
to `.env` for local configuration. Treat `data/` and generated artifacts as
potentially sensitive; use sanitized fixtures in tests.

## Commits and Pull Requests

Write imperative, focused commit subjects, such as `Add database specialist`.
Pull requests should explain the behavior change, include test commands and
results, link related issues, and attach screenshots or sample reports when
output formats change.

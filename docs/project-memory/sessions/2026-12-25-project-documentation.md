# 2026-12-25: project documentation and memory (DOC-001)

- **Objective:** let any assistant or developer continue without the chat history.
- **Initial state:** complete application with technical documents; no `AGENTS.md`, requirements,
  backlog or handoff; no Git repository.
- **Skills used:** none.
- **Files inspected:** repository structure, all documents, `pyproject.toml`, `.gitignore`, the imports
  between packages, resolver, storage, configuration page, results page, theme tokens, test inventory
  and the owner's specification.

## Files

**Created:** `AGENTS.md`, `CLAUDE.md`, `CHANGELOG.md`, `docs/PROJECT_OVERVIEW.md`,
`docs/REQUIREMENTS.md`, all of `docs/project-memory/`.

**Modified:** `README.md`, `.gitignore`, `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT.md`,
`docs/TESTING.md`, `docs/IMPLEMENTATION_PLAN.md`.

No file in `src/`, `tests/`, `scripts/` or `packaging/` was changed, nor `pyproject.toml`.

## Summary

- Decisions and accepted deviations moved from `ARCHITECTURE.md` to `DECISIONS.md`, and open manual
  tests from `TESTING.md` to `TASKS.md`, so that each fact has one home.
- `ARCHITECTURE.md` said that dependencies point one way. The code shows that `core` and `platform`
  import each other; the document now describes this.
- `IMPLEMENTATION_PLAN.md` is marked as historical.
- Decision: ADR-011.

## Commands and results

- The three test groups in parallel: 169 passed, 0 failed, 0 skipped.
- `ruff check` and `ruff format --check`: clean.
- `scripts/smoke_real_nslookup.py`: five expected outcomes with public example names.
- A temporary script checked theme contrast: five pairs below 4.5:1.
- `.gitignore` was tested in a temporary Git repository with synthetic files.
- Links between documents, task and issue IDs were checked. A checksum of the application files was the
  same before and after.

## Issues found

ISS-003 (company name in tests), ISS-004 (contrast), ISS-005 (no version control), ISS-011 (message
covers controls). None was fixed, because this task was limited to documentation.

## Remaining work and next step

See [TASKS.md](../TASKS.md). Start with TEST-002.

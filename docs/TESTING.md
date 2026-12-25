# Testing

```sh
python -m pytest              # everything
python -m pytest tests/unit   # one group; the groups can run at the same time
```

No automated test sends a DNS query: `FakeRunner` in `tests/conftest.py` stands in for `nslookup`.

| Group | Covers |
|---|---|
| `tests/unit` | Validation, matching, Windows and macOS parsing, commands, retries, timeouts, rate limiting |
| `tests/integration` | Persistence, migrations, backup and restore, runs, pause, resume, cancel, history, import, export, icon files, launcher scripts |
| `tests/ui` | Dialogs, navigation, themes, filters, live updates, keyboard use, window sizes, 10,000 rows |

## Manual checks

- `python scripts/smoke_real_nslookup.py` sends five queries for public example names.
- `python scripts/screenshots.py OUTPUT_FOLDER` renders all pages in both themes.

## Results and open checks

The latest results are in the [test report](project-memory/TEST_REPORT.md). Checks that still need a
person or another computer are in [TASKS.md](project-memory/TASKS.md).

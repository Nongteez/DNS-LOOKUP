# Testing

```sh
python -m pytest              # everything
python -m pytest tests/unit   # one group; the groups can run at the same time
```

Tests never use the user's data: the remembered storage location and the clipboard are replaced.

No automated test sends a DNS query: `FakeRunner` in `tests/conftest.py` stands in for `nslookup`. `FakeCurl` stands in for `curl`;
only `tests/integration/test_curl.py` starts the real one, against servers on 127.0.0.1.
`runner.calls` lists every process that would have started, which proves that an analysis starts none.

| Group | Covers |
|---|---|
| `tests/unit` | Validation, matching, analysis modules, Windows and macOS parsing, commands, retries, timeouts, rate limiting, resolvers, contrast, layer rules |
| `tests/integration` | Persistence, migrations, analysis sessions, reference profiles and their images, reports, resolver comparison, backup and restore, runs, pause, resume, cancel, history, import, export, icon files, launcher scripts |
| `tests/ui` | First launch, data update, resolver selection, analysis tabs, comparison view, macOS menus, dialogs, navigation, themes, filters, live updates, keyboard use, window sizes, 10,000 rows |

## Manual checks

- `python scripts/smoke_real_nslookup.py` sends five queries for public example names. With `--public` it
  also compares the system server with all built-in public servers (27 queries).
- `python scripts/screenshots.py OUTPUT_FOLDER` renders all pages in both themes.

- `python scripts/direct_screenshots.py OUTPUT_FOLDER light|dark` renders Direct Access with every detail tab and filter, and `python scripts/direct_samples.py
  OUTPUT_FOLDER` writes a report of every format. Both use made-up data and send nothing.

## Results and open checks

The latest results are in the [test report](project-memory/TEST_REPORT.md). Checks that still need a
person or another computer are in [TASKS.md](project-memory/TASKS.md).

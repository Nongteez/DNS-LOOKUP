# Development

Read [AGENTS.md](../AGENTS.md) first. It holds the rules and the workflow for every change.

Set up the environment as described in the README, then:

```sh
python -m ruff format .
python -m ruff check .
python -m pytest
```

Use a throwaway data folder while developing: `python -m waf_dns_inspector --storage-dir ./tmp-data`.

## Practical notes

- Add colours and sizes to the tokens, not to pages.
- Show user text with `label()`, and use `ui.text.tooltip()` for tooltips.
- Raise an `AppError` with a helpful message for expected failures; pages show it.
- Slow work goes through `workers.task.run_in_background`.
- Use `example.com` names and private or documentation addresses in tests. Never use customer data.

## Add an icon

Copy the SVG from the `lucide-static` package to `assets/icons` and use it by name.

# Working on cuttingboard

## Make targets

- `make setup`: sync the environment and install the git hooks.
- `make lint`: run the pre-commit checks on every file.
- `make typecheck`: run ty over the project.
- `make test`: the fast Python tests (`not slow`).
- `make test-js`: the front-end tests, run with Node.
- `make test-browser`: the browser tests (`slow`), which need Chromium.
- `make test-all`: every lane above.

## Rules

- `check_settings(settings, spec)` holds every rule for the setting traits (slots, measures, breakouts). The browser repairs slots the same way; `tests/slot_cases.json` is the shared table, and both sides must accept and repair its rows identically.
- `_spec` and `_data` are the two payloads synced to the browser. Their shape is defined in the design spec under `docs/`; change them there first.
- Formulas are parsed, never evaluated. No text from a caller is ever passed to `eval`, `exec` or a shell.
- The Python tests run in the default lane; browser tests are marked `slow` and run in their own lane.

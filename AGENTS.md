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

- `check_settings(settings, spec)` (`CuttingBoard`) and `check_tree_settings(settings, table)` (`MetricTree`) hold every rule for their setting traits. The browser repairs slots and writes numbers as Python does: both sides run the shared rows of `tests/slot_cases.json` and `tests/number_cases.json`.
- The payloads synced to the browser are `_spec` and `_data` (`CuttingBoard`) and `_view`, `_request` and `_refusal` (`MetricTree`). Their shape is defined in `docs/development/design.md`; change them there first.
- Formulas are parsed, never evaluated. No text from a caller is ever passed to `eval`, `exec` or a shell.
- The Python tests run in the default lane; browser tests are marked `slow` and run in their own lane.

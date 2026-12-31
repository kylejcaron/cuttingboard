.PHONY: setup lint typecheck test test-js test-browser test-all

setup:
	uv sync
	uv run prek install --scope repo

lint:
	SKIP=no-commit-to-branch uv run prek run --all-files

typecheck:
	uv run ty check

test:
	uv run pytest -m "not slow"

# Runs the front-end tests once any exist; until then there is nothing to run.
test-js:
	@if ls tests/*.test.mjs >/dev/null 2>&1; then node --test 'tests/*.test.mjs'; else echo "no front-end tests yet"; fi

test-browser:
	@uv run pytest -m slow; status=$$?; if [ $$status -eq 5 ]; then echo "no browser tests yet"; else exit $$status; fi

test-all: test test-js test-browser

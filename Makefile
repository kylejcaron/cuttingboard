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

test-js:
	node --test 'tests/*.test.mjs'

test-browser:
	uv run pytest -m slow

test-all: test test-js test-browser

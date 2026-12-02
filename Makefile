.DEFAULT_GOAL := help

install:
	@echo "install dependencies (dev group included)"
	uv sync

run:
	@echo "run server"
	uv run uvicorn application.main:main_app --host 0.0.0.0 --port 8085 --reload

format:
	@echo "format"
	uv run ruff format
	uv run ruff check --fix .

lint:
	@echo "lint"
	uv run ruff check application tests
	uv run ruff format --check application tests
	uv run mypy .

help:
	@echo "Usage: make [command]"
	@echo ""
	@echo "Commands:"
	@grep -E '^[a-zA-Z0-9_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}'; {printf "  %-20s %s\n", $$1, $$2}'
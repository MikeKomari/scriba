.DEFAULT_GOAL := help
.PHONY: help install lint typecheck test check db-up db-down up demo evaluate

help: ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

install: ## Install Python dependencies with uv
	uv sync

lint: ## Ruff lint and format check
	uv run ruff check .
	uv run ruff format --check .

typecheck: ## mypy strict on src/
	uv run mypy

test: ## Run the test suite
	uv run pytest

check: lint typecheck test ## Everything CI runs

db-up: ## Start PostgreSQL only
	docker compose up -d db

db-down: ## Stop PostgreSQL
	docker compose down

up: ## Start the full stack (available from Phase 5)
	@echo "make up: not built yet (Phase 5)"; exit 1

demo: ## Process the sample batch (available from Phase 5)
	@echo "make demo: not built yet (Phase 5)"; exit 1

evaluate: ## Write reports/evaluation.md (available from Phase 1)
	@echo "make evaluate: not built yet (Phase 1)"; exit 1

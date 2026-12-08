.DEFAULT_GOAL := help
.PHONY: help install lint typecheck test ui-check check db-up db-down up demo data evaluate calibrate

help: ## List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

install: ## Install Python and UI dependencies
	uv sync
	cd ui && npm ci --no-audit --no-fund

lint: ## Ruff lint and format check
	uv run ruff check .
	uv run ruff format --check .

typecheck: ## mypy strict on src/
	uv run mypy

test: ## Run the test suite
	uv run pytest

ui-check: ## UI typecheck and unit tests
	cd ui && npm run typecheck && npm test

check: lint typecheck test ui-check ## Everything CI runs

db-up: ## Start PostgreSQL only
	docker compose up -d db

db-down: ## Stop PostgreSQL
	docker compose down

up: ## Start the full stack (available from Phase 5)
	@echo "make up: not built yet (Phase 5)"; exit 1

demo: ## Process the sample batch (available from Phase 5)
	@echo "make demo: not built yet (Phase 5)"; exit 1

data: ## Build synthetic invoices and download CORD receipts into data/
	@test -f data/synthetic/manifest.jsonl || uv run python -m scriba.datagen --seed 42 --n 400 --out data/synthetic
	uv run python -c "from pathlib import Path; from scriba.datasets.cord import fetch; fetch(Path('data/cord'))"

evaluate: data ## Write reports/evaluation.md (all three approaches, test split)
	uv run python -m scriba.evaluation --split test --approaches baseline,single_pass,agent

calibrate: data ## Tune confidence on the validation split; writes reports/calibration.md
	uv run python -m scriba.evaluation --split validation --datasets synthetic --approaches agent \
		--out reports/validation
	uv run python -m scriba.evaluation.calibrate --runs reports/validation/runs.pkl

.DEFAULT_GOAL := help
.PHONY: help install lint typecheck test ui-check check db-up up down demo data evaluate calibrate gate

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

up: ## Start database, API, worker and web UI (creates .env on first run)
	@sh scripts/init-env.sh
	docker compose up -d --build --wait
	@echo "Scriba is running: web UI http://localhost:$${UI_PORT:-3000}  API http://localhost:$${API_PORT:-8000}"

down: ## Stop the stack (data stays in Docker volumes)
	docker compose down

demo: ## Upload a sample batch of synthetic invoices and wait for processing
	docker compose exec -T api python -m scriba.demo

data: ## Build synthetic invoices and download CORD receipts into data/
	@test -f data/synthetic/manifest.jsonl || uv run python -m scriba.datagen --seed 42 --n 400 --out data/synthetic
	uv run python -c "from pathlib import Path; from scriba.datasets.cord import fetch; fetch(Path('data/cord'))"

evaluate: data ## Write reports/evaluation.md (all three approaches, test split)
	uv run python -m scriba.evaluation --split test --approaches baseline,single_pass,agent

gate: ## Evaluation gate run in CI: baseline accuracy floor and injection safety (synthetic test split)
	@test -f data/synthetic/manifest.jsonl || uv run python -m scriba.datagen --seed 42 --n 400 --out data/synthetic
	uv run python -m scriba.evaluation --approaches baseline --datasets synthetic --split test --out reports/gate
	uv run python -m scriba.evaluation.gate --runs reports/gate/runs.pkl

calibrate: data ## Tune confidence on the validation split; writes reports/calibration.md
	uv run python -m scriba.evaluation --split validation --datasets synthetic --approaches agent \
		--out reports/validation
	uv run python -m scriba.evaluation.calibrate --runs reports/validation/runs.pkl

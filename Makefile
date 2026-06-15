# queuecockpit developer tasks. Requires `uv` (https://docs.astral.sh/uv/).
.DEFAULT_GOAL := help
.PHONY: help install lint format type test cov check web web-install dev build docker clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

install: ## Create the virtualenv and install all dependencies
	uv sync

lint: ## Lint with ruff
	uv run ruff check .

format: ## Auto-format with ruff
	uv run ruff format .
	uv run ruff check --fix .

type: ## Type-check with mypy (strict)
	uv run mypy queuecockpit

test: ## Run the test suite
	uv run pytest

cov: ## Run tests with a coverage report
	uv run pytest --cov=queuecockpit --cov-report=term-missing --cov-report=xml

check: lint type test ## Run lint, types and tests (CI parity)

web-install: ## Install frontend dependencies
	cd web && npm ci

web: ## Build the frontend into queuecockpit/web/static
	cd web && npm run build

dev: ## Run the dashboard against a local Redis (http://localhost:8000/cockpit)
	uv run queuecockpit serve --redis-url redis://localhost:6379

build: web ## Build the wheel (frontend first, then the Python package)
	uv build

docker: ## Build the Docker image
	docker build -t queuecockpit:dev .

clean: ## Remove build/test caches and artifacts
	rm -rf dist build .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml
	find . -type d -name __pycache__ -prune -exec rm -rf {} +

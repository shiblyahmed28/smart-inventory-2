# Smart Inventory: developer commands. `make help` lists them.
SHELL := /bin/bash
COMPOSE ?= docker compose --profile dev
s ?=
# Use every core: pytest workers (one database each), vitest threads and the independent checks side by side.
JOBS ?= $(shell nproc)
PYTEST_ARGS ?= -n $(JOBS)

.DEFAULT_GOAL := help
.PHONY: ledger-verify check-lint check-backend check-frontend help up down ps logs build migrate makemigrations migrate-check seed shell dbshell check test e2e fmt lint schema backup

help: ## List the targets
	@grep -E '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[1m%-16s\033[0m %s\n", $$1, $$2}'

up: ## Build and start every service (docker compose up -d --build)
	$(COMPOSE) up -d --build --wait --wait-timeout 180

down: ## Stop the stack (use `make down v=-v` to also delete volumes)
	$(COMPOSE) down $(v)

ps: ## Show service status and health
	$(COMPOSE) ps

logs: ## Tail logs: make logs s=backend
	$(COMPOSE) logs -f --tail=100 $(s)

build: ## Build images without starting
	$(COMPOSE) build

migrate: ## Run Django migrations
	$(COMPOSE) exec backend python manage.py migrate

makemigrations: ## Create migrations
	$(COMPOSE) exec backend python manage.py makemigrations

migrate-check: ## Fail on missing migrations; migrate a scratch database from zero
	$(COMPOSE) up -d --wait postgres redis
	$(COMPOSE) run --rm --build -T backend python manage.py migrate_check

ledger-verify: ## Rebuild balances from the ledger and compare (exit code 1 on a mismatch)
	$(COMPOSE) exec backend python manage.py ledger_verify

seed: ## Load demo data (seed_demo; idempotent). `make seed a="--reset"` resets first (dev only)
	$(COMPOSE) exec backend python manage.py seed_demo $(a)

shell: ## Django shell
	$(COMPOSE) exec backend python manage.py shell

dbshell: ## psql into the app database
	$(COMPOSE) exec postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$${POSTGRES_DB:-smart_inventory}"'

check: ## ruff, black, mypy, import-linter, pytest (in Docker), frontend checks, compose validation (all in parallel)
	@$(MAKE) -j3 -O check-lint check-backend check-frontend
	@echo "== compose =="
	@docker compose config -q && echo "docker-compose.yml valid"
	@for v in $$(grep -o 'DEV_ORIGIN_[A-Z]*' deploy/keycloak/realm-export.json | sort -u); do \
		grep -q "^ *$$v:" docker-compose.prod.yml || { echo "docker-compose.prod.yml does not set $$v"; exit 1; }; \
	done; echo "production realm origins set"
	@echo "check: OK"

check-lint:
	@echo "== backend: lint, types, import contracts =="
	cd backend && uv run ruff check . && uv run black --check . && uv run mypy . && uv run lint-imports

check-backend:
	@echo "== backend: pytest on $(JOBS) workers (needs postgres + redis, started here) =="
	$(COMPOSE) up -d --wait postgres redis mailpit
	$(COMPOSE) run --rm --build -T backend pytest $(PYTEST_ARGS) -m "not timing"
	$(COMPOSE) run --rm -T backend pytest -m timing

check-frontend:
	@echo "== frontend =="
	cd frontend && pnpm install --frozen-lockfile && pnpm lint && pnpm typecheck && pnpm i18n:check && pnpm test

test: ## Backend + frontend unit tests only
	$(COMPOSE) up -d --wait postgres redis mailpit
	$(COMPOSE) run --rm --build -T backend pytest $(PYTEST_ARGS) -m "not timing"
	$(COMPOSE) run --rm -T backend pytest -m timing
	cd frontend && pnpm test

e2e: ## Playwright against the seeded, running stack (make seed first). E2E_BASE_URL defaults to :8080; E2E_USER+E2E_PASSWORD override the demo users
	cd frontend && pnpm install --frozen-lockfile && pnpm exec playwright test

fmt: ## Format code
	cd backend && uv run ruff check --fix . && uv run black .
	@if [ -f frontend/node_modules/.bin/prettier ]; then cd frontend && pnpm exec prettier --write .; fi

lint: ## Lint code
	cd backend && uv run ruff check . && uv run black --check .
	cd frontend && pnpm lint && pnpm i18n:check

schema: ## Regenerate docs/openapi.yaml (no database needed)
	cd backend && DJANGO_SETTINGS_MODULE=config.settings.dev uv run python manage.py spectacular --file ../docs/openapi.yaml --validate

backup: ## Back up the production stack (nightly schedule: 14.3)
	./deploy/scripts/backup.sh

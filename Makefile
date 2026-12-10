COMPOSE ?= docker compose
PNPM ?= corepack pnpm
WAIT_ATTEMPTS ?= 30

.PHONY: start up backend-up migrate wait-for-db down logs build check \
	up-checked test-coverage test lint backend-test backend-lint frontend-install frontend-dev \
	frontend-build frontend-test frontend-lint frontend-format \
	frontend-format-check frontend-e2e-install frontend-e2e \
	research-observability research-cost research-log taskiq-probe \
	virtual-company-backup virtual-company-restore virtual-company-verify \
	virtual-company-recover

RESEARCH_REPORT_ARGS = $(if $(RUN_ID),--run-id $(RUN_ID),) $(if $(CAMPAIGN_ID),--campaign-id $(CAMPAIGN_ID),)
SOURCE_DB ?= virtual_company
BACKUP_DIR ?= $(HOME)/Downloads/virtual-company-backups

start: up

up: migrate
	$(COMPOSE) up -d --build app frontend worker redis

up-checked: test-coverage
	$(MAKE) up

backend-up: migrate
	$(COMPOSE) up -d app worker redis

migrate:
	$(COMPOSE) up -d postgres
	$(MAKE) wait-for-db
	$(COMPOSE) run --rm --build --no-deps app uv run --no-dev alembic upgrade head

wait-for-db:
	@attempt=0; \
	until $(COMPOSE) exec -T postgres pg_isready -U virtual_company -d virtual_company >/dev/null 2>&1; do \
		attempt=$$((attempt + 1)); \
		if [ $$attempt -ge $(WAIT_ATTEMPTS) ]; then \
			echo "PostgreSQL did not become ready after $(WAIT_ATTEMPTS) attempts." >&2; \
			exit 1; \
		fi; \
		echo "Waiting for PostgreSQL..."; \
		sleep 1; \
	done

down:
	$(COMPOSE) down

down-reset:
	$(COMPOSE) down -v

logs:
	$(COMPOSE) logs -f app frontend

research-observability:
	uv run python -m virtual_company.observability.research_report summary $(RESEARCH_REPORT_ARGS)

research-cost:
	uv run python -m virtual_company.observability.research_report cost $(RESEARCH_REPORT_ARGS)

research-log:
	uv run python -m virtual_company.observability.research_report log $(RESEARCH_REPORT_ARGS)

build:
	$(COMPOSE) build app frontend worker

taskiq-probe:
	$(COMPOSE) exec worker uv run --no-dev python -m virtual_company.task_queue.enqueue_probe

virtual-company-backup:
	@COMPOSE="$(COMPOSE)" SOURCE_DB="$(SOURCE_DB)" BACKUP_DIR="$(BACKUP_DIR)" bash scripts/backup-virtual-company.sh

virtual-company-restore:
	@COMPOSE="$(COMPOSE)" BACKUP="$(BACKUP)" TARGET_DB="$(TARGET_DB)" bash scripts/restore-virtual-company.sh

virtual-company-verify:
	@COMPOSE="$(COMPOSE)" BACKUP="$(BACKUP)" bash scripts/verify-virtual-company.sh

virtual-company-recover:
	@COMPOSE="$(COMPOSE)" BACKUP="$(BACKUP)" bash scripts/recover-virtual-company.sh

backend-test:
	uv run pytest

test-coverage:
	@set -eu; \
	container_name="virtual-company-test-$$$$"; \
	cleanup() { \
		status=$$?; \
		trap - EXIT; \
		if docker container inspect "$$container_name" >/dev/null 2>&1; then \
			if ! docker rm -f "$$container_name" >/dev/null 2>&1; then \
				echo "Failed to remove disposable PostgreSQL container." >&2; \
				if [ "$$status" -eq 0 ]; then status=1; fi; \
			fi; \
		fi; \
		exit "$$status"; \
	}; \
	trap cleanup EXIT; \
	trap 'exit 129' HUP; \
	trap 'exit 130' INT; \
	trap 'exit 143' TERM; \
	docker run --rm -d --name "$$container_name" \
		-e POSTGRES_DB=virtual_company_test \
		-e POSTGRES_USER=virtual_company_test \
		-e POSTGRES_PASSWORD=virtual_company_test \
		-p 127.0.0.1::5432 postgres:16 >/dev/null; \
	attempt=0; \
	until docker exec "$$container_name" pg_isready -h 127.0.0.1 \
		-U virtual_company_test -d virtual_company_test >/dev/null 2>&1; do \
		attempt=$$((attempt + 1)); \
		if [ "$$attempt" -ge "$(WAIT_ATTEMPTS)" ]; then \
			echo "Disposable PostgreSQL did not become ready." >&2; \
			exit 1; \
		fi; \
		sleep 1; \
	done; \
	port="$$(docker port "$$container_name" 5432/tcp | sed 's/.*://')"; \
	ENGAGEMENT_TEST_DATABASE_URL="postgresql+asyncpg://virtual_company_test:virtual_company_test@127.0.0.1:$$port/virtual_company_test" \
	PYTEST_ADDOPTS="--cov --cov-report=term-missing --cov-fail-under=85" \
		$(MAKE) backend-test

backend-lint:
	uv run ruff check .

frontend-install:
	cd frontend && $(PNPM) install

frontend-dev:
	cd frontend && $(PNPM) dev

frontend-build:
	cd frontend && $(PNPM) build

frontend-test:
	cd frontend && $(PNPM) test:run

frontend-lint:
	cd frontend && $(PNPM) lint

frontend-format:
	cd frontend && $(PNPM) format

frontend-format-check:
	cd frontend && $(PNPM) format:check

frontend-e2e-install:
	cd frontend && $(PNPM) exec playwright install chromium

frontend-e2e:
	cd frontend && $(PNPM) test:e2e

test: backend-test frontend-test

lint: backend-lint frontend-lint

check: lint frontend-format-check test frontend-build

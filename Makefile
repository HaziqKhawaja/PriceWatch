.PHONY: up down test lint migrate logs openapi fe-types fe-test fe-lint logs-fe seed-history check-url

up:
	docker compose up --build -d

down:
	docker compose down

test:
	docker compose up -d --wait db-test
	docker compose run --rm api pytest

lint:
	docker compose run --rm --no-deps api sh -c "ruff check . && ruff format --check ."

migrate:
	docker compose run --rm api alembic upgrade head

logs:
	docker compose logs -f api

openapi:
	mkdir -p frontend
	docker compose run --rm --no-deps -T -v "$(CURDIR)":/app -e SCHEDULER_ENABLED=false api python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=2))" > frontend/openapi.json

fe-types: openapi
	docker compose run --rm --no-deps frontend npm run gen:api

fe-test:
	docker compose run --rm --no-deps frontend npm run test:coverage

fe-lint:
	docker compose run --rm --no-deps frontend sh -c "npm run lint && npm run typecheck && npm run format:check"

logs-fe:
	docker compose logs -f frontend

seed-history:
	docker compose run --rm -v "$(CURDIR)":/app -e SCHEDULER_ENABLED=false api python -m app.seed_history $(ARGS)

# Usage: make check-url URL=https://store.example/product. One page request; no DB writes.
check-url:
	docker compose run --rm api python -m app.cli check_url $(URL)

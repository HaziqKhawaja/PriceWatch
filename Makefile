.PHONY: up down test lint migrate logs openapi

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

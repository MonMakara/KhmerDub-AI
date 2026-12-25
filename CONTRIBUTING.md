# Contributing to KhmerDub AI

Thank you for your interest in contributing to **KhmerDub AI**.

## Development Principles

1. **Docker-First Workflow**: Run the application, backend tests, and frontend builds inside Docker containers (`compose.yaml`) rather than installing dependencies globally on the host OS.
2. **Keep It Simple (KISS)**: Preserve the modular monolith architecture (FastAPI + SQLAlchemy + React/Vite/TypeScript). Keep AI provider logic abstracted under `backend/app/services/`.
3. **Explicit Error Handling**: Avoid bare `except:` blocks or silently swallowing media/audio processing errors.
4. **Type Safety**: Use Python 3.11 type annotations on the backend and TypeScript strict mode (`tsc --noEmit`) on the frontend.

## Local Setup

```bash
git clone https://github.com/MonMakara/KhmerDub-AI.git
cd KhmerDub-AI
cp .env.example .env
docker compose up -d --build
```

## Running Verification Checks

Before opening a pull request, run the full verification suite inside Docker:

```bash
# Backend unit & integration tests
docker compose exec -T backend pytest -v

# Frontend TypeScript check & production build
docker compose exec -T frontend sh -c "npm run typecheck && npm run build"

# Verify Alembic migrations have a single head
docker compose exec -T backend alembic heads
```

## Database Migrations

If you modify SQLAlchemy models in `backend/app/models/`, generate and test an Alembic migration:

```bash
docker compose exec backend alembic revision --autogenerate -m "describe_schema_change"
docker compose exec backend alembic upgrade head
```

## Pull Request Checklist

- [ ] Code changes stay focused on a single bug fix or feature.
- [ ] New or modified backend logic includes pytest coverage in `backend/tests/`.
- [ ] No secrets, `.env` files, personal paths, or generated media files under `data/` are committed.
- [ ] `pytest` and `npm run typecheck && npm run build` pass cleanly.

# Snapfeed API

[![CI](https://github.com/Babajide777/snapfeed-api/actions/workflows/ci.yml/badge.svg)](https://github.com/Babajide777/snapfeed-api/actions/workflows/ci.yml)

A production-grade media-sharing API: posts with image and video uploads, JWT authentication, and streaming AI-generated captions.

**Stack:** FastAPI · Pydantic v2 · async SQLAlchemy · PostgreSQL · Alembic · ImageKit · Docker · uv

## Status

| Stage | Scope | Status |
|---|---|---|
| 1 | Project scaffold: config, logging, error handling, health checks, tests, CI | ✅ |
| 2 | Posts API with schemas | ⏳ |
| 3 | PostgreSQL persistence and migrations | ⏳ |
| 4 | Media upload and post deletion | ⏳ |
| 5 | JWT authentication | ⏳ |
| 6 | Owner-scoped authorisation | ⏳ |
| 7 | Containerised API | ⏳ |
| 8 | Streamlit frontend | ⏳ |
| 9 | Streaming AI captions | ⏳ |

## Getting started

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.13 for you).

```bash
uv sync
cp .env.example .env
uv run uvicorn app.main:app --reload
```

- API docs: http://localhost:8000/docs
- Liveness: `GET /health`
- Readiness: `GET /ready`

## Development

```bash
uv run pre-commit install        # run lint, format and type checks on every commit
uv run pytest --cov              # tests with coverage (CI fails below 90%)
uv run ruff check . && uv run ruff format .
uv run mypy
```

## Project layout

```
app/
├── main.py            # application factory and ASGI entrypoint
├── api/
│   ├── deps.py        # shared dependencies
│   ├── health.py      # /health and /ready (unversioned)
│   └── v1/
│       ├── router.py  # aggregates v1 resource routers
│       └── routes/    # one module per resource
├── core/              # config, logging, middleware, exceptions
├── models/            # SQLAlchemy ORM models
├── repositories/      # data-access layer
├── schemas/           # Pydantic request and response models
└── services/          # business logic
tests/                 # mirrors app/
```

## Conventions

- **Errors** share one envelope: `{"error": {"code", "message", "details", "request_id"}}`.
- **Request IDs**: every response carries `X-Request-ID`. A valid incoming one is reused, and the ID appears in every log line.
- **Logging**: structured JSON in deployed environments, console output locally (`LOG_JSON=false`).
- **Config** comes only from environment variables. See `.env.example`.
- **Commits** follow [Conventional Commits](https://www.conventionalcommits.org/).

## Licence

MIT

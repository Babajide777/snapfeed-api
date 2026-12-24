# Snapfeed API

[![CI](https://github.com/Babajide777/snapfeed-api/actions/workflows/ci.yml/badge.svg)](https://github.com/Babajide777/snapfeed-api/actions/workflows/ci.yml)

A production-grade media-sharing API: posts with image and video uploads, JWT authentication, and streaming AI-generated captions.

**Stack:** FastAPI · Pydantic v2 · async SQLAlchemy · PostgreSQL · Alembic · ImageKit · Docker · uv

## Status

| Stage | Scope | Status |
|---|---|---|
| 1 | Project scaffold: config, logging, error handling, health checks, tests, CI | ✅ |
| 2 | Posts API on PostgreSQL: async SQLAlchemy, Alembic, cursor pagination | ✅ |
| 3 | Media upload and post deletion | ⏳ |
| 4 | JWT authentication | ⏳ |
| 5 | Owner-scoped authorisation | ⏳ |
| 6 | Containerised API | ⏳ |
| 7 | Streamlit frontend | ⏳ |
| 8 | Streaming AI captions | ⏳ |

## Getting started

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.13 for you) and Docker.

```bash
uv sync
cp .env.example .env               # set POSTGRES_PASSWORD; Compose won't start without it
docker compose up -d db            # Postgres 17, plus a snapfeed_test database
uv run alembic upgrade head        # apply migrations
uv run uvicorn app.main:app --reload
```

- API docs: http://localhost:8000/docs
- Liveness: `GET /health`
- Readiness: `GET /ready` (checks the database)

### Database GUI (pgAdmin)

```bash
docker compose --profile tools up -d    # starts pgAdmin alongside the database
```

Open http://localhost:5050 → **Servers → Snapfeed (local)** (pre-registered; enter the
`POSTGRES_PASSWORD` once and tick *Save password*). Browse rows with right-click on a
table → **View/Edit Data → All Rows**. pgAdmin only starts when you pass `--profile tools`,
and every Compose port is bound to `127.0.0.1`.

## API

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/posts` | Create a post. Returns `201` with a `Location` header. |
| `GET` | `/api/v1/posts?limit=20&cursor=…` | Newest-first feed with keyset pagination. Pass `next_cursor` back as `cursor`. |
| `GET` | `/api/v1/posts/{post_id}` | Fetch one post. |

## Migrations

```bash
uv run alembic revision --autogenerate -m "describe the change"   # then review the file
uv run alembic upgrade head
uv run alembic downgrade -1
```

CI fails if a model changes without a matching migration.

## Development

```bash
uv run pre-commit install        # run lint, format and type checks on every commit
uv run pytest --cov              # needs the Compose db; CI fails below 90% coverage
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
├── core/              # config, logging, middleware, exceptions, pagination
├── db/                # declarative base, engine and session
├── models/            # SQLAlchemy ORM models
├── repositories/      # data-access layer
├── schemas/           # Pydantic request and response models
└── services/          # business logic
migrations/            # Alembic environment and revisions
tests/                 # mirrors app/
```

## Conventions

- **Errors** share one envelope: `{"error": {"code", "message", "details", "request_id"}}`.
- **Request IDs**: every response carries `X-Request-ID`. A valid incoming one is reused, and the ID appears in every log line.
- **Logging**: structured JSON in deployed environments, console output locally (`LOG_JSON=false`).
- **Transactions**: repositories flush and services commit, so one request is one unit of work.
- **Tests** run against real Postgres. The schema is built from the migrations, each test runs in a rolled-back transaction, and the suite refuses to run against any database not named `*_test`.
- **Config** comes only from environment variables. See `.env.example`.
- **Commits** follow [Conventional Commits](https://www.conventionalcommits.org/).

## Licence

MIT

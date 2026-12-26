# Snapfeed API

[![CI](https://github.com/Babajide777/snapfeed-api/actions/workflows/ci.yml/badge.svg)](https://github.com/Babajide777/snapfeed-api/actions/workflows/ci.yml)

A production-grade media-sharing API: image and video posts stored on Cloudinary, JWT authentication, and streaming AI-generated captions.

**Stack:** FastAPI · Pydantic v2 · async SQLAlchemy · PostgreSQL · Alembic · Celery · Redis · Cloudinary · JWT (PyJWT) · Argon2 · Docker · uv

## Status

| Stage | Scope | Status |
|---|---|---|
| 1 | Project scaffold: config, logging, error handling, health checks, tests, CI | ✅ |
| 2 | Posts API on PostgreSQL: async SQLAlchemy, Alembic, cursor pagination | ✅ |
| 3 | Image and video uploads (Cloudinary) and post deletion | ✅ |
| 4 | Background jobs: Celery and Redis | ✅ |
| 5 | Containerised API and worker | ✅ |
| 6 | JWT authentication with rotating refresh tokens | ✅ |
| 7 | Owner-scoped authorisation | ✅ |
| 8 | Streamlit frontend | ⏳ |
| 9 | Streaming AI captions | ⏳ |

## Getting started

Requires Docker. Everything runs in Compose: Postgres, Redis, a one-off migration step,
the API and the Celery worker.

```bash
cp .env.example .env               # set POSTGRES_PASSWORD and the CLOUDINARY_* keys
docker compose up -d --build       # db, redis, migrate, api, worker
docker compose logs -f api worker  # follow the logs
```

- API docs: http://localhost:8000/docs
- Liveness: `GET /health`
- Readiness: `GET /ready` (checks the database)

**Live reload:** `docker compose up --watch` syncs changes in `app/` into the containers.
The API reloads, the worker restarts, and editing `uv.lock` rebuilds the image.

**Dev tools:** `docker compose --profile tools up -d` also starts pgAdmin
(http://localhost:5050) and Flower (http://localhost:5555). Add `COMPOSE_PROFILES=tools`
to `.env` to start them every time.

### Running outside Docker

For debugging, or a faster test loop:

```bash
uv sync
docker compose up -d db redis
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
uv run celery -A app.jobs.celery_app worker --loglevel=INFO   # add --pool=solo on Windows
```

Stop the `api` and `worker` containers first (`docker compose stop api worker`) so the ports don't clash.

### Production image

The `Dockerfile` builds one image for both roles. It runs as a non-root user, logs JSON, and has
`ENVIRONMENT=production`, so the docs are disabled.

```bash
docker build -t snapfeed-api .
docker run --env-file prod.env snapfeed-api alembic upgrade head        # run once per release
docker run --env-file prod.env -p 8000:8000 snapfeed-api                # API
docker run --env-file prod.env snapfeed-api celery -A app.jobs.celery_app worker --loglevel=INFO
```

Supply configuration through environment variables (`DATABASE_URL`, `REDIS_URL`, `JWT_SECRET_KEY` and `CLOUDINARY_*`).
The image won't start without `JWT_SECRET_KEY`.
`WEB_CONCURRENCY` sets the number of API processes, and `FORWARDED_ALLOW_IPS` should be your load balancer's address.

### Background jobs

Slow or retryable work runs in a Celery worker, with Redis as the broker. Jobs live in
`app/jobs/`, one subpackage per job type. Services queue them through small protocols
such as `MediaJobs`, so they never import Celery.

| Job | Queued when | Behaviour |
|---|---|---|
| `media.delete` | a post is deleted, or saving a new post fails after its upload | idempotent; up to 8 retries with exponential backoff and jitter (capped at 10 minutes) |

Jobs are acknowledged only after they finish, so a worker crash redelivers the job rather than losing it.
The worker runs in Compose. Without one, jobs wait safely in Redis until a worker starts.
If Redis is unreachable, the request still succeeds and the file is logged as `orphaned_media`.
For a dashboard, `docker compose --profile tools up -d` starts Flower at http://localhost:5555.

### Database GUI (pgAdmin)

```bash
docker compose --profile tools up -d    # starts pgAdmin alongside the database
```

Open http://localhost:5050 → **Servers → Snapfeed (local)** (pre-registered; enter the
`POSTGRES_PASSWORD` once and tick *Save password*). Browse rows with right-click on a
table → **View/Edit Data → All Rows**. pgAdmin only starts when you pass `--profile tools`,
and every Compose port is bound to `127.0.0.1`.

## API

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/api/v1/auth/register` | — | Create an account (JSON). Returns `201`, or `409` if the email is taken. |
| `POST` | `/api/v1/auth/login` | — | OAuth2 password form (`username` = email). Returns an access and refresh token pair. |
| `POST` | `/api/v1/auth/refresh` | — | Exchange a refresh token for a new pair. The old refresh token stops working. |
| `POST` | `/api/v1/auth/logout` | — | End the session a refresh token belongs to. Returns `204`. |
| `GET` | `/api/v1/users/me` | Bearer | The authenticated user. |
| `POST` | `/api/v1/posts` | Bearer | Multipart upload: `file` (required) and `caption` (optional). Returns `201` with a `Location` header. |
| `GET` | `/api/v1/posts?limit=20&cursor=…` | — | Newest-first feed with keyset pagination. Pass `next_cursor` back as `cursor`. |
| `GET` | `/api/v1/posts/{post_id}` | — | Fetch one post. |
| `DELETE` | `/api/v1/posts/{post_id}` | Bearer (owner) | Delete one of your posts and its file. Returns `204`, or `403` for someone else's post. |

In `/docs`, use **Authorize** with your email and password. Swagger then sends the token automatically.

```bash
curl -X POST localhost:8000/api/v1/auth/register -H 'Content-Type: application/json' \
  -d '{"email":"ada@example.com","password":"correct-horse-battery","display_name":"Ada"}'
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/login \
  -d 'username=ada@example.com&password=correct-horse-battery' | jq -r .access_token)
curl -H "Authorization: Bearer $TOKEN" -F "file=@photo.jpg" -F "caption=Sunset" \
  localhost:8000/api/v1/posts
```

### Authentication

- **Passwords** are hashed with Argon2id. Hashes made with older parameters are upgraded on the next login.
- **Login failures** return the same `401` whether the email doesn't exist or the password is wrong. Unknown emails still run a hash, so response timing doesn't reveal which emails exist.
- **Access tokens** are HS256 JWTs that last 15 minutes. Each carries `iss`, `aud`, `exp` and a `type` claim, and decoding pins the algorithm.
- **Refresh tokens** are random strings that last 30 days. Only their SHA-256 hash is stored.
- **Rotation:** every refresh revokes the presented token and issues a new one, under a row lock so two simultaneous refreshes can't both succeed.
- **Reuse detection:** replaying an already-rotated refresh token revokes the whole session, because it means someone else has a copy.
- **Authorisation** rules live in `app/policies/`, one module per resource. Services call them, so every rule is in one place. Today, only a post's owner can delete it; anyone else gets `403`. That's `403` rather than `404` because posts are public, so hiding their existence would protect nothing.
- **Secrets:** `JWT_SECRET_KEY` is required in staging and production, and the app refuses to start without it.

### Media uploads

- **Types:** JPEG, PNG, GIF, WebP, MP4, MOV and WebM. The type is detected from the file's bytes; its name and declared Content-Type are ignored.
- **Limits:** 10 MB per image and 100 MB per video by default (`MAX_IMAGE_BYTES`, `MAX_VIDEO_BYTES`). Bodies over the largest limit are refused with `413` before they're read.
- **Consistency:** the file is uploaded first, then the post is saved; if saving fails, the file's deletion is queued. Deleting a post commits the row's removal first, then queues the file's deletion, so a post never points at missing media.
- **Storage** sits behind a `MediaStorage` interface (`app/storage/`), so Cloudinary can be swapped out without touching the posts code.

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
uv run pytest --cov              # needs `docker compose up -d db`; CI fails below 90% coverage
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
│   └── security/      # password hashing and token signing
├── db/                # declarative base, engine and session
├── jobs/              # Celery app; one subpackage per job type (media/)
├── models/            # SQLAlchemy ORM models
├── policies/          # authorisation rules, one module per resource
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

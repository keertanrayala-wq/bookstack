# BookStack

BookStack is a backend API for VIT Vellore library catalogue discovery and circulation. It supports student registration and borrowing, staff catalogue/copy management, active loan tracking, and return history.

## Stack

- Python 3.11+
- FastAPI (interactive OpenAPI docs at `/docs`)
- SQLAlchemy 2 and SQLite by default; set `DATABASE_URL` for PostgreSQL or another SQLAlchemy database
- pytest and HTTPX for API tests

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export TOKEN_SECRET='replace-with-a-long-random-secret'
uvicorn app.main:app --reload
```

The default database is `./bookstack.db`. Tables are created on startup. To configure the first staff account, run this once:

```bash
STAFF_EMAIL=library@vit.ac.in STAFF_PASSWORD='change-this-password' python -m app.bootstrap_staff
```

The staff bootstrap command creates or promotes the configured account. Student accounts use `POST /auth/register`; registration always creates a student. Sign in at `POST /auth/login`, then send the returned token as `Authorization: Bearer <token>`.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./bookstack.db` | SQLAlchemy connection string |
| `TOKEN_SECRET` | development placeholder | HMAC signing secret for bearer tokens; set a strong secret in deployments |
| `LOAN_DAYS` | `14` | Loan period in days |
| `STAFF_EMAIL` | none | Bootstrap staff email |
| `STAFF_PASSWORD` | none | Bootstrap staff password (8+ characters) |
| `STAFF_NAME` | `Library Staff` | Bootstrap staff display name |

## API overview

- `POST /auth/register`, `POST /auth/login`
- `GET /books`, `GET /books/{book_id}`: title/author/ISBN search, department filter, availability filter, pagination
- `POST /books/{book_id}/borrow`, `POST /loans/{loan_id}/return`
- `GET /me/loans?history=false`: current loans by default; set `history=true` for all loans
- Staff: `POST /staff/books`, `PATCH /staff/books/{book_id}`, `POST /staff/books/{book_id}/copies`, `DELETE /staff/books/{book_id}`, `GET /staff/loans`
- `GET /health`

Interactive docs: `http://localhost:8000/docs`; OpenAPI JSON: `http://localhost:8000/openapi.json`.

## Container run and deployment

A container image and Compose setup are included for deployment on a Docker host:

```bash
export TOKEN_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
docker compose up --build -d
```

The Compose setup stores the SQLite database in a persistent named volume. For a hosted multi-instance deployment, configure `DATABASE_URL` to a managed PostgreSQL database, set a strong `TOKEN_SECRET`, and configure the host to pass its `PORT` environment variable. The image listens on that port. The first staff user can be provisioned with `docker compose run --rm -e STAFF_EMAIL=library@vit.ac.in -e STAFF_PASSWORD='change-this-password' api python -m app.bootstrap_staff`.

A Render Blueprint is provided in `render.yaml`. The live API is [https://bookstack-api-8cen.onrender.com](https://bookstack-api-8cen.onrender.com); health is available at [`/health`](https://bookstack-api-8cen.onrender.com/health) and interactive API docs are at [`/docs`](https://bookstack-api-8cen.onrender.com/docs).

The Render web service uses SQLite on Render's free ephemeral filesystem, so no database upgrade is needed. Free services can spin down when idle, and stored catalogue, account, and loan data can be lost after a restart, spin-down, or redeploy. The original free Postgres resource is unused by the API and can expire without affecting it.

The deployed catalogue starts empty. Its data may reset when the free service spins down or restarts. In the Render service Shell, run `STAFF_EMAIL=library@vit.ac.in STAFF_PASSWORD='choose-a-strong-password' python -m app.bootstrap_staff` to create the first staff account. Student registration is available through the public API.

## Tests

```bash
python -m pip install -r requirements.txt
pytest
```

GitHub Actions runs this same test suite on pushes and pull requests.

Tests cover catalogue discovery and updates, successful borrowing and return, unavailable copies, history, duplicate registration and ISBN, authorization, and staff circulation views.

## Deployment

For a production deployment with persistent data, set a unique `TOKEN_SECRET` and use a persistent database volume or managed PostgreSQL. For production schema evolution, create versioned Alembic migrations before applying schema changes; current startup creates the initial schema for convenient local setup.

# Backend V1.0 — BE-00 Foundation

This directory contains the FastAPI service foundation. BE-00 deliberately provides infrastructure only; product APIs are implemented in later modules.

## Confirmed stack

- Python 3.12
- FastAPI
- SQLAlchemy 2.x, synchronous sessions
- Pydantic 2.x and pydantic-settings
- MySQL 8.0.46 with PyMySQL
- pytest

Dependency ranges are recorded in requirements.txt. CI installs them in a clean Python 3.12 environment.

## Local setup

Run these commands from this directory:

1. Create and activate a Python 3.12 virtual environment.
2. Copy .env.example to .env and set the local MySQL connection values.
3. Install dependencies with: python -m pip install -r requirements.txt
4. Start the API with: uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
5. Check liveness at http://127.0.0.1:8000/health and readiness at http://127.0.0.1:8000/health/ready.

The readiness endpoint executes SELECT 1 against the configured database. It returns only a generic unavailable status when the connection fails; it never returns credentials or connection details.

## Database safety

- Read database/README.md before initializing or upgrading any database.
- CI creates an isolated, disposable MySQL 8.0.46 database, then applies the repository schema and migrations 002, 003, and 004.
- Do not run initialization scripts against an existing development or production database as a shortcut.
- SQLAlchemy reflects and maps the existing 15 tables. It does not create, alter, or drop tables.
- Do not use Base.metadata.create_all(), Alembic autogeneration, or ORM-driven schema changes. Structural changes remain reviewed SQL migrations.

For database integration tests, set RUN_DB_INTEGRATION=1 and configure APP_DB_* environment variables to point to an isolated test database. Without that flag, database integration tests are skipped.

## BE-00 scope

Included: application startup, settings, database engine/session lifecycle, reflection-only ORM mapping, request IDs, common success/error/pagination helpers, safe exception handling, log redaction, CORS configuration, health checks, unit tests, and MySQL-backed CI.

Not included: login, business endpoints, admin endpoints, image upload, data import, or production deployment.

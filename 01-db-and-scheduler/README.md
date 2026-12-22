# Option 1 — Database, Migrations & External Scheduler

PostgreSQL schema, Alembic + versioned SQL migrations, and cron runners that both execute due jobs and reap stuck `processing` tasks.

## Apply Migrations (Alembic — recommended)
```sh
pip install -r requirements-migrations.txt
export DATABASE_URL="postgresql://digitwin:change-me@localhost:5432/digitwin"
alembic upgrade head
```

To inspect SQL without applying:
```sh
alembic upgrade head --sql
```

## Fresh SQL Install (alternative)
```sh
psql "$DATABASE_URL" -f db/schema.sql
```

## Cron Scheduler
Configure `MANUS_WORKER_URL` and `MANUS_WORKER_TOKEN` as GitHub Actions or Cloudflare Worker secrets. Each run invokes:
1. `POST /internal/reap-stuck-tasks`
2. `GET /internal/find-due-jobs`
3. `POST /internal/wake`

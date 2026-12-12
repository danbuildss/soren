# Setup

Claude will walk you through these one at a time. You never paste keys into chat — they
go straight into Supabase or GitHub.

1. **Supabase project** — create a new project named `soren` (free tier).
2. **App login** — in Supabase → SQL Editor, run (choose your own strong password):
   `create role soren_app login password 'YOUR-PASSWORD';`
3. **GitHub Secrets** (repo → Settings → Secrets and variables → Actions):
   - `DATABASE_ADMIN_URL` — Supabase → Connect → *Session pooler* URI (the `postgres` user)
   - `DATABASE_URL` — the same URI with user `soren_app.<project-ref>` and its password
   - `API_FOOTBALL_KEY` — from the API-Football dashboard (free plan first)
   - `FOOTBALL_DATA_ORG_TOKEN` — from football-data.org (free plan)
4. **Run workflows** (repo → Actions): `db-migrate`, then `providers-check`, then
   `ingest-history`.

## Local development

```bash
uv venv -p 3.12 && uv pip install -e '.[dev,models]'
```

```bash
cp .env.example .env   # fill in values; .env is git-ignored
```

```bash
soren ingest history --dry-run   # fetch + validate, store nothing, no database needed
```

Tests that need a database run when `TEST_DATABASE_URL` points at a disposable Postgres.

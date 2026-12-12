# soren.

**Intelligence in play.** An autonomous football intelligence and forecasting research
system: reliable data → statistical probabilities → evidence-backed research → immutable
forecasts → honest self-evaluation.

Soren is a research system — not a tipster, bookmaker or wagering platform.

- Brief: [`docs/BRIEF.md`](docs/BRIEF.md)
- Architecture: [`ARCHITECTURE.md`](ARCHITECTURE.md) · Methodology: [`METHODOLOGY.md`](METHODOLOGY.md)
- Decisions awaiting approval: [`DECISIONS.md`](DECISIONS.md) · Progress: [`STATUS.md`](STATUS.md)
- Data audit: [`docs/data-audit.md`](docs/data-audit.md) · Coverage: [`reports/`](reports/)
- Setup: [`docs/SETUP.md`](docs/SETUP.md)

## CLI

| Command | What it does |
|---|---|
| `soren db migrate` | apply SQL migrations |
| `soren ingest history [--dry-run]` | ingest OpenFootball seasons (idempotent) |
| `soren report coverage` | regenerate the dataset coverage report from the database |
| `soren providers check` | verify access to every data provider |
| `soren status` | recent job runs |

Python 3.12 · Pydantic · HTTPX · psycopg · Supabase Postgres · penaltyblog (Phase 2) ·
GitHub Actions · pytest.

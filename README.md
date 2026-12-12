# soren.

**Intelligence in play.** An autonomous football intelligence and forecasting research
system: reliable data → statistical probabilities → evidence-backed research → immutable
forecasts → honest self-evaluation.

Soren is a research system — not a tipster, bookmaker or wagering platform.

- Brief: [`docs/BRIEF.md`](docs/BRIEF.md) · Plan: [`PLAN.md`](PLAN.md) · Tasks: [`TASKS.md`](TASKS.md) · Build log: [`NOTES.md`](NOTES.md)
- Architecture: [`ARCHITECTURE.md`](ARCHITECTURE.md) · Methodology: [`METHODOLOGY.md`](METHODOLOGY.md)
- Decisions awaiting approval: [`DECISIONS.md`](DECISIONS.md) · Progress: [`STATUS.md`](STATUS.md)
- Data audit: [`docs/data-audit.md`](docs/data-audit.md) · Coverage: [`reports/`](reports/)
- Setup: [`docs/SETUP.md`](docs/SETUP.md) · Providers: [`docs/PROVIDERS.md`](docs/PROVIDERS.md) · Security: [`docs/SECURITY.md`](docs/SECURITY.md)
- Full document map: see the end of [`PLAN.md`](PLAN.md)

## CLI

| Command | What it does |
|---|---|
| `soren db migrate` | apply SQL migrations |
| `soren ingest history [--dry-run]` | ingest OpenFootball seasons (idempotent) |
| `soren report coverage` | regenerate the dataset coverage report from the database |
| `soren providers check` | verify access to every data provider |
| `soren backtest run` | walk-forward backtest of all models → `reports/evaluation_en.1.md` |
| `soren ingest confirm` | confirm this season's results with football-data.co.uk (D-009) |
| `soren forecast live` | store live forecasts for the next 7 days |
| `soren resolve` | resolve finished matches and score live forecasts |
| `soren report live` | upcoming forecasts + scorecard → `reports/live_en.1.md` |
| `soren health` | fail if data, jobs or forecasts are not healthy |
| `soren backup export / verify / restore` | weekly backup and emergency restore |
| `soren status` | recent job runs |

Python 3.12 · Pydantic · HTTPX · psycopg · Supabase Postgres · penaltyblog (Phase 2) ·
GitHub Actions · pytest.

# Notes — build log

A running record of what we did, what we found and why, newest session first.
Every session adds an entry. Decisions themselves live in `DECISIONS.md`.

---

## 2026-12-12 — Session 1: foundation & historical data

**Asked:** Dan sent the founding brief (`docs/BRIEF.md`) and asked to start with the
architecture, provider access and the historical data pipeline.

**Built**
- Project skeleton (Python 3.12), config files, CLI.
- Database migrations, tested on a real PostgreSQL 16:
  - `0001` foundation: competitions, seasons, teams, provider mappings, raw snapshots,
    fixtures, observations, data-quality issues, job runs, API request log.
  - `0002` forecast ledger: forecasts can never be edited or deleted; live forecasts are
    stamped by the database clock and refused after kickoff; backtests must use a training
    cutoff before kickoff; probabilities must add up to 1.
  - `0003` least-privilege grants for the `soren_app` login.
- OpenFootball import: download → check → store; safe to re-run.
- Access checks for API-Football and Football-Data.org.
- GitHub workflows: `ci`, `db-migrate`, `providers-check`, `ingest-history`.
- 71 automated tests.

**Verified**
- Live import: 17 seasons (2010-11 → 2026-27), 6,460 fixtures, 6,130 with results.
  Second run changed nothing.
- Result rates look realistic (e.g. home wins dropped to 37.9% in 2020-21, the
  empty-stadium season; 2023-24 averaged 3.28 goals).
- Licences: OpenFootball CC0 (public domain); penaltyblog MIT, installs on Python 3.12.

**Found in the data** (details: `docs/data-audit.md`)
- 66 matches in 2019-20 dated a year early → fixed by a narrow rule, each fix logged.
- This season's file has results only up to 20 Sep (Matchday 5); 90 results missing →
  marked "result unavailable"; live results must come from API-Football.
- 56 spellings for 42 clubs → explicit name list; unknown names stop the import.
- 0-0 results are written three different ways → all handled.

**Bugs caught by tests before shipping**
- Ledger used reserved Postgres error codes → removed.
- A forecast revision could skip linking to the previous one → now enforced.
- The ingest workflow would have run migrations with the restricted login → split into a
  separate admin-only `db-migrate` workflow.
- Coverage report called single-source scores "verified" → reworded.

**Could not do**
- Reach API-Football / Football-Data.org: no keys yet, and the build sandbox blocks those
  sites. To be checked with the `providers-check` workflow on GitHub.
- Use Supabase: project not created yet (Dan is creating it).

**Follow-up in the same session:** Dan asked for a full phased plan, all planned
documents and this notes file → added `PLAN.md`, `TASKS.md`, `NOTES.md` and starter
files for `docs/PROVIDERS.md`, `SECURITY.md`, `EVALUATION.md`, `RESEARCH.md`,
`TELEGRAM.md`, `OPERATIONS.md`.

**Commits:** `c4383b0` Phase 1 · `dcb652a` report wording · (this update).

**Next:** Supabase project → secrets → run workflows (Phase 1b); then Phase 2.

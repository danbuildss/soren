# Status

_Last updated: 2026-12-12 (night)_

**Now:** Phase 2 (models and backtest) is built and tested locally, and its pull request
is open. Next, Dan runs the `backtest` workflow on the real Supabase data.

## Phase 2 — Statistical engine & backtest: built, awaiting the real run
- Models: league-frequency, Elo (own) and Dixon-Coles (penaltyblog).
- Walk-forward weekly backtest with leakage tests; scores are RPS, Brier, log loss,
  calibration and goal markets. See `docs/EVALUATION.md`.
- Local run (as of 2026-12-12, OpenFootball-only copy): 4,487 matches on the common set.
  Elo and Dixon-Coles are clearly better than the baseline (details in `NOTES.md`).
- 114 tests passing.

## Phase 1 — Foundation & historical pipeline: built, awaiting your review

Done and verified in this session:
- Architecture, methodology and data-audit docs.
- Schema migrations (`0001` foundation, `0002` append-only forecast ledger, `0003` app
  role grants), tested against a real PostgreSQL 16.
- OpenFootball historical pipeline: fetch → validate → store, idempotent, with raw
  snapshots, provider mappings and a data-quality log.
- Live run against real data: 17 seasons, 6,460 fixtures, 6,130 with results; second run
  changed nothing (idempotent). See `reports/dataset_coverage_en.1.md`.
- 71 automated tests passing (identity mapping, parsing/validation, provider failures,
  budgets, idempotency, duplicate job runs, forecast immutability, temporal rules,
  least-privilege grants).
- CLI: `soren db migrate | ingest history | report coverage | providers check | status`.
- GitHub Actions: `ci`, `providers-check` (manual), `ingest-history` (weekly + manual).

Not done / blocked:
- Live API-Football and Football-Data.org access: no keys yet, and the build sandbox's
  network does not allow those hosts. Verify via the `providers-check` workflow.
- Supabase connected (2026-12-12): migrations applied, 17 seasons loaded via GitHub Actions.
- Phases 2–6 not started (see `DECISIONS.md` D-006).

## Next
Full plan: `PLAN.md` · checklist: `TASKS.md` · log: `NOTES.md`.
1. Review `DECISIONS.md` and approve or change D-001…D-008.
2. Setup (one step at a time, see `docs/SETUP.md`): Supabase, keys, GitHub Secrets.
3. Phase 2: statistical models and walk-forward backtest.

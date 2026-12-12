# Status

_Last updated: 2026-12-12 15:18 UTC_

**Now:** Phase 3 (live forecasts and automatic scoring) is built and tested, and its pull
request is open. After the merge, the twice-daily `sync-current` run will download
results, score finished matches and store forecasts for the next 7 days.

## Phase 3 — Live data & live forecasts: built, awaiting first real run
- Live forecasts are stored before kickoff, with revisions only on new inputs.
- Stale data leads to abstention. Postponements are handled.
- Resolutions and scores are append-only, and corrections supersede.
- `reports/live_en.1.md` shows upcoming chances and the scorecard.
- Open: a second free results source (D-009). Results are labelled single-source until
  then.

## Phase 2 — Statistical engine & backtest: done
- Models: league-frequency, Elo (own) and Dixon-Coles (penaltyblog).
- Real backtest (as of 2026-12-12 15:05 UTC): 4,575 matches on the common set.
  RPS: baseline 0.2324, Elo 0.2012, Dixon-Coles 0.2004. Both models are clearly better
  than the baseline; there is no edge on goal markets. See
  `reports/evaluation_en.1.md`.
- 14,100 backtest forecasts are stored in the append-only ledger.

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

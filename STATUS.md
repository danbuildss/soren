# Status

_Last updated: 2026-12-13 18:19 UTC_

**Now:** Soren is live (Phase 3) and its backend is hardened (D-015). The second free
results source, football-data.co.uk (D-009), is merged. Backups work. The first run
failed because of a bug in the check step. After the fix, run 48995561812 (as of
2026-12-12 16:07 UTC) passed export, verify and all health checks, and the alert issue
closed itself. Weekly backups now run on Sundays at 03:23 UTC.
The first unattended scheduled run is 22:47 UTC tonight.

**Research done** (`research/`, `BUILD_PLAN.md`). Dan approved D-017 (private read-only
Telegram bot), D-018 (sync every 3 hours) and D-019 (typed questions through Bankr's AI,
capped at $5 a day). D-016 (the market yardstick) still waits for Dan.

## Live now (as of 2026-12-13 14:40 UTC)
- Telegram bot @asksorenbot answers Dan; AI chat through Bankr works (first answer
  08:57 UTC, passed the number check).
- cron-job.org starts the bot every 10 minutes, the data run every 3 hours and the
  backup weekly (D-020). Token expires 2027-03-13.
- **Open:** 4 played matches have no final result from FPL, so nothing is scored yet and
  forecasts for new matches abstain. Diagnostics added to name them.

## Bookmaker comparison (D-016): merged; first run timed out, loading made faster
- Loads 17 seasons of bookmaker odds and compares Soren's past forecasts with the market.
- First run (as of 2026-12-13 17:29 UTC) stored 2010-11 to 2016-17 before its time limit;
  batched saving is in review, then `market-compare` is rerun.
- **Open (as of 18:19 UTC):** the cron-job.org data timer has not fired since 14:32 UTC
  (Dan ran syncs by hand). The missing results were FPL scores stuck at "provisional";
  D-022 (approved) uses them after 6 hours, flagged; fix in review.
- D-021 (paper positions for Dan's own Polymarket decisions) approved; roadmap in
  `BUILD_PLAN.md`.

## Telegram bot (D-017, D-018, D-019): live
- Commands, typed questions (AI with a number check and a $5/day cap), daily briefing.
- Private: allowlisted user ids only. Read-only. Message text is never stored.
- To go live: merge, run `db-migrate` (migration `0004`), add the secrets
  (`docs/TELEGRAM.md` → Setup).

## Backend hardening (D-015): built, awaiting merge and first runs
- `soren health` in `sync-current` and `backup`; alerts as GitHub issues (email).
- Weekly `backup` workflow; `soren backup verify/restore`.
- Runbook: `docs/OPERATIONS.md`. D-009 options: `docs/PROVIDERS.md`.

## Phase 3 — Live data & live forecasts: running; exit check Matchday 16 (from 19 Dec)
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

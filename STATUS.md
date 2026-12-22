# Status

_Last updated: 2026-12-22 13:30 UTC_

**Newest (as of 2026-12-22):**
- D-028 (paper positions) was approved and built: `/paper`, `/papers` and migration 0010.
  It needs the `db-migrate` workflow run once after merging.
- Matchday 16 is complete, and all 10 results are confirmed by two sources. Three-way
  comparison (market-compare run 51057049296, 2026-12-22 ~12:30 UTC), over the 10 matches
  with all three prices: log loss Soren 0.910, Polymarket 0.856, bookmaker average closing
  0.859. The 2026-27 football-data.co.uk file has no Pinnacle prices.

**Earlier (as of 2026-12-21):**
- D-029 is built (team news from FPL, rest days, "every call counts"). It needs the
  `db-migrate` workflow run once after merging (migration 0009).
- D-028 (paper positions) is written and waits for Dan's yes.
- Matchday 16: 9 of 10 played. The interim numbers are in NOTES part 33.

**Earlier (as of 2026-12-19 10:37 UTC):** D-027 is live. The always-on bot runs on
Render's free plan, and Dan's `/today` was answered in seconds. cron-job.org keeps it
awake every 10 minutes. The GitHub telegram-poll job now only sends pre-match notes and
verdicts. Fallback: the `telegram-webhook` workflow ("delete").

**Now:** Soren is live (Phase 3) and its backend is hardened (D-015). The second free
results source, football-data.co.uk (D-009), is merged. Backups work. The first run
failed because of a bug in the check step. After the fix, run 48995561812 (as of
2026-12-12 16:07 UTC) passed export, verify and all health checks, and the alert issue
closed itself. Weekly backups now run on Sundays at 03:23 UTC.
The first unattended scheduled run is 22:47 UTC tonight.

**Research done** (`research/`, `BUILD_PLAN.md`). Dan approved D-017 (private read-only
Telegram bot), D-018 (sync every 3 hours) and D-019 (typed questions through Bankr's AI,
capped at $5 a day). D-016 (the market yardstick) and D-021 approved and built.

## Live now (as of 2026-12-13 14:40 UTC)
- Telegram bot @asksorenbot answers Dan; AI chat through Bankr works (first answer
  08:57 UTC, passed the number check).
- cron-job.org starts the bot every 10 minutes, the data run every 3 hours and the
  backup weekly (D-020). Token expires 2027-03-13.
- The 4 missing 12 Dec results were FPL scores stuck at "provisional"; fixed by D-022.

## Bookmaker comparison (D-016): first result in
- 17 seasons of odds loaded (6,220 matches, as of 2026-12-13 19:55 UTC).
- The bookmaker market beats every Soren model (Pinnacle closing log loss 0.9524 vs
  Dixon-Coles 0.9713, 4,276 matches). The fixed value rule shows negative closing-line
  value (-3.5%, t = -21.2): no edge. D-021 stays at stage 1 (measure).
- D-022 (approved): FPL provisional scores used after 6 hours; results flowing again,
  health green as of 18:37 UTC.
- The cron-job.org "soren data" timer runs on its own every 3 hours since 23:00 UTC
  13 Dec (as of 2026-12-14 09:12 UTC). **Open:** the "soren polymarket" timer has not
  fired on its own yet.
- D-023 approved (Polymarket prices, read-only, vs Pinnacle). Collector live since
  21:43 UTC (migration 0006, cron-job.org every 15 minutes); prices about 24 h, 3 h, 1 h
  and 20 minutes before each kickoff.
- D-024: past Polymarket prices read back for all 530 linkable matches. Result (as of
  2026-12-15 09:21 UTC, 520 with a bookmaker price): Polymarket's last price and the
  bookmaker close are about equally accurate (log loss 1.0242 vs 1.0227, no clear
  difference); average gap 1.1 points per outcome at the start.
- D-025 approved: Soren's identity, a clearer briefing, a note before each kick-off and
  a verdict after each match. Live (migration 0008 applied 2026-12-14).
- D-026 approved (2026-12-15): Soren's soul files, a one-line take per match, `/week`
  roundup (also answerable in chat) and the current run on `/record`. Built (in review).
  Lighter layout built 2026-12-15 (one line per match in lists; full card on /match).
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

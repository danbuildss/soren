# Tasks

`[x]` done · `[ ]` to do · **(Dan)** = founder action. Phases and exit checks: `PLAN.md`.

## Phase 1 — Foundation & historical data ✅
- [x] Architecture, methodology, brief, decisions, status docs
- [x] Database schema: foundation, append-only forecast ledger, app role
- [x] Canonical team identities (42 clubs, 56 spellings)
- [x] Provider HTTP client (retries, budgets, request log, cache)
- [x] OpenFootball import with validation and data-quality log
- [x] Duplicate-run protection for jobs
- [x] Coverage report generated from the database
- [x] API-Football / Football-Data.org access checks (code)
- [x] GitHub workflows: ci, db-migrate, providers-check, ingest-history
- [x] 71 tests passing
- [x] Plan, tasks, notes and document map

## Phase 1b — Connect services ⏳
- [x] **(Dan)** Create Supabase project `soren` (2026-12-12)
- [x] **(Dan)** Create `soren_app` database login
- [x] **(Dan)** API-Football account + key (free plan)
- [ ] **(Dan)** Football-Data.org account + token (free plan) — **paused**: browser showed a safety warning on 2026-12-12; optional source, revisit later
- [ ] **(Dan)** Add 4 GitHub Secrets — 3 of 4 done (`DATABASE_ADMIN_URL`, `DATABASE_URL`, `API_FOOTBALL_KEY`)
- [x] Run `db-migrate` workflow (2026-12-12, all 3 migrations applied)
- [x] Run `providers-check`; confirm free-plan coverage of 2026-27 (D-004) — **Free plan refused 2026; paid plan needed for live data**
- [x] Run `ingest-history` into Supabase (2026-12-12: 17 seasons, 6,460 fixtures)
- [ ] Add API-Football / Football-Data.org team ids to `config/teams/en.1.toml`
- [ ] Fill in `docs/PROVIDERS.md`
- [ ] **(Dan)** Approve D-001 … D-003, D-005, D-006, D-008, D-009 (D-010–D-013 decided)

## Phase 2 — Statistical engine & backtest
- [x] League-frequency baseline
- [x] Elo ratings (own history) + ordered-logit draw model
- [x] Dixon-Coles via penaltyblog (time-decay weights)
- [x] Probability validation (1X2, over 2.5, BTTS, scorelines)
- [x] Walk-forward backtest with leakage tests
- [x] Scoring: Brier, log loss, RPS, calibration, paired bootstrap
- [x] Evaluation report code + `docs/EVALUATION.md`
- [x] **(Dan)** Run the `backtest` workflow on Supabase data
- [x] Commit the first real `reports/evaluation_en.1.md`

## Phase 3 — Live data & live forecasts
- [x] Current-season fixtures + results sync — **free FPL feed instead of API-Football (D-010/D-011)**; brought forward 2026-12-12
- [x] First two-source result check (FPL vs OpenFootball, matchdays 1–5)
- [x] Second free source for checking scores — football-data.co.uk (D-009)
- [x] Result resolution and scoring (postponed → left unresolved until replayed)
- [x] Abstention rules (download > 36 h old, played match without result > 6 h)
- [x] Live forecasts stored before kickoff, twice daily, revision only on new inputs
- [x] Live report `reports/live_en.1.md` (upcoming + scorecard)
- [x] **(Dan)** Run `sync-current` once after merge; first 33 live forecasts stored
- [ ] Exit check: Matchday 16 (from 19 Dec) forecast before kickoff and scored after
- [ ] Standings, injuries, lineups

## Backend hardening (D-015, approved 2026-12-12)
- [x] Health check (`soren health`) in `sync-current` and `backup`
- [x] Failure alerts: GitHub issue + email, auto-closes on recovery
- [x] Weekly backup (artifact, 90 days) + verified restore
- [x] Supabase pausing checked: twice-daily writes keep it active (docs/OPERATIONS.md)
- [x] D-009 options researched; football-data.co.uk probe in `providers-check`
- [x] **(Dan)** Run `providers-check`; picked football-data.co.uk for D-009
- [x] Build the second source (observations only; disagreement fails health)
- [x] **(Dan)** Run `backup` once: failed at verify (large payloads), fixed
- [x] **(Dan)** Run `backup` again after the fix: green, issue #8 closed itself
- [x] Study the reference projects from the brief (`docs/REFERENCES.md`)
- [x] Code-level research of the Tier 1–4 references (`research/`, `BUILD_PLAN.md`)
- [x] **(Dan)** Decide D-017 (Telegram MVP) and D-018 (sync every 3 hours): approved
- [x] **(Dan)** Decide D-016 (betting odds as an evaluation yardstick only): approved
- [x] **(Dan)** D-021 (decision support for Dan's own Polymarket positions, paper first): approved
- [x] Build the bookmaker comparison (odds import + report + workflow)
- [x] **(Dan)** Run `db-migrate` (0005)
- [x] Batch the odds saving (first run timed out after 7 seasons)
- [x] **(Dan)** Rerun `market-compare`; read the result (market better; no edge)
- [x] Find why 12 Dec results were missing (FPL stuck on provisional)
- [x] D-022 approved: use provisional full-time scores after 6 hours, flagged
- [x] **(Dan)** Check the cron-job.org "soren data" timer (has not fired since 14:32 UTC)
- [ ] Optional: map older seasons' football-data.co.uk names to confirm 17 seasons of history

## Phase 4 — Research agents
- [ ] **(Dan)** Approve LLM provider (D-007) and daily AI budget
- [ ] Scout, Skeptic, Synthesis
- [ ] Evidence storage with sources and timestamps
- [ ] Spend tracking + daily cap
- [ ] `docs/RESEARCH.md`

## Phase 5 — Telegram & automation
- [x] **(Dan)** Create bot with BotFather
- [x] Commands: /today /match /performance /status /sources /help (D-017)
- [x] Allowlist enforcement + tests
- [x] Typed questions through Bankr's AI, number check, $5/day cap (D-019)
- [x] Sync every 3 hours (D-018)
- [x] **(Dan)** Merge; run `db-migrate`; add secrets `TELEGRAM_BOT_TOKEN`,
      `TELEGRAM_ALLOWED_USER_IDS`, `BANKR_LLM_KEY`; send `/start`
- [x] **(Dan)** cron-job.org timers for bot, data and backup (D-020)
- [ ] Find out why FPL has not finalised 4 played matches (diagnostics added)
- [ ] **(Dan)** Renew the cron-job.org GitHub token before 2027-03-13
- [ ] **(Dan)** Optional: repository variable `TELEGRAM_ENABLED` = 1 for briefings
- [ ] Check the first real AI reply and the logged cost against Bankr's credit page
- [ ] Later: /report /history
- [ ] Idea (after Jan 2027): paper strategy templates with honest live records (NOTES part 36)
- [ ] Scheduled workflows: fixtures, research, publication, results, evaluation
- [x] Daily briefing (today's matches + yesterday's results)
- [x] `docs/TELEGRAM.md`
- [x] Always-on bot on Render: webhook server, blueprint, fallback workflow (D-027)
- [x] **(Dan)** Render: create the Blueprint and type in the 4 secrets (D-027)
- [x] **(Dan)** cron-job.org: keep-awake timer for the Render `/health` page
- [x] Team news from FPL, rest days, "every call counts" on /record (D-029)
- [x] **(Dan)** Approve the paper-positions rule (D-028), 2026-12-22
- [x] Paper positions: /paper, /papers, migration 0010 (D-028)
- [ ] **(Dan)** After merging: run `db-migrate` once (migration 0010)
- [x] Matchday 16 review: Soren vs Polymarket vs bookmakers (`soren report live-markets`)

## Phase 6 — End-to-end & private beta
- [ ] Full matchday dry run (Matchday 16)
- [ ] Check timestamps, sources, access, costs
- [ ] `docs/OPERATIONS.md` + final evaluation report
- [ ] **(Dan)** Invite 2–3 testers

## Phase 7 — Optional
- [x] **(Dan)** Decide D-023 (Polymarket collector, read-only): approved
- [x] Polymarket discovery probe (`soren polymarket probe`)
- [x] **(Dan)** Run `polymarket-probe` (3 runs; match markets found)
- [x] Polymarket read-only collector (D-023)
- [x] **(Dan)** db-migrate (0006) and a cron-job.org timer for `polymarket-collect` (every 15 min)
- [ ] Polymarket vs Pinnacle report (after Matchday 16 closing prices)
- [x] **(Dan)** Decide D-024 (read back past Polymarket prices): approved
- [x] Past-price reader and Polymarket vs bookmakers report (D-024)
- [x] **(Dan)** db-migrate (0007), then run `polymarket-history`
- [x] Add any team names the first `polymarket-history` run could not map; run it again
- [x] **(Dan)** Decide D-025 (Soren's identity, clearer briefing, pre-match notes, verdicts): approved
- [x] Build D-025
- [x] **(Dan)** db-migrate (0008)
- [x] **(Dan)** Decide D-026 (Soren's soul, one-line take, /week, scorecard): approved
- [x] Build D-026
- [x] Restyle the messages (Dan asked me to design it)
- [x] **(Dan)** Fix the cron-job.org "soren polymarket" timer (runs since 15 Dec)

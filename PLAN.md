# Soren — Build plan

_Written 2026-12-12. Each phase starts only when its entry in `DECISIONS.md` is approved.
"Dan" = founder actions; "Claude" = engineering. Progress is ticked in `TASKS.md`; what
actually happened is logged in `NOTES.md`._

## The loop we are building

```
discover fixtures → forecast (statistics) → research (evidence) → check (skeptic)
→ publish to Telegram (timestamped, locked) → resolve result → score → report
```

Everything below exists to make that loop run on its own, honestly.

## Timeline at a glance

| Phase | What | Who | Target | State |
|---|---|---|---|---|
| 1 | Foundation & historical data | Claude | 12 Dec | ✅ Done |
| 1b | Connect services (Supabase, keys, GitHub Secrets) | Dan + Claude | 12 Dec | ⏳ Next |
| 2 | Statistical models + backtest on past seasons | Claude | 13 Dec | Not started |
| 3 | Live data + live forecasts | Claude | 14–16 Dec | Not started |
| 4 | Research agents (Scout, Skeptic, Synthesis) | Claude | 16–17 Dec | Not started |
| 5 | Telegram bot + automation + self-scoring | Dan + Claude | 17–18 Dec | Not started |
| 6 | End-to-end test + private beta | Dan + Claude | 19 Dec (Matchday 16) | Not started |
| 7 | Optional: Polymarket read-only comparison | Claude | after beta | Not started |

**Honest note on the 13 December target:** Phases 1–2 (data + models + backtest report)
are realistic by 13 Dec. The full hands-free loop also needs live data, research and
Telegram, and needs keys/accounts from Dan. Proposed first fully automatic matchday:
**Matchday 16 on 19 Dec 2026** (date from OpenFootball's fixture list; to be confirmed
with API-Football). See D-008.

---

## Phase 1 — Foundation & historical data ✅
**Goal:** a trustworthy database of past results.
- Architecture, schema, append-only forecast ledger, team identities, data pipeline, tests.
- **Exit check (met):** 17 seasons / 6,460 fixtures stored; re-run changes nothing;
  71 tests pass.

## Phase 1b — Connect services ✅
**Goal:** Soren runs against the real database and real providers.
- Dan: create Supabase project `soren`; create the `soren_app` login; get API-Football
  key (free plan first) and Football-Data.org token; add 4 GitHub Secrets
  (`DATABASE_ADMIN_URL`, `DATABASE_URL`, `API_FOOTBALL_KEY`, `FOOTBALL_DATA_ORG_TOKEN`).
- Claude: run `db-migrate`, `providers-check`, `ingest-history` workflows; confirm whether
  API-Football's free plan covers 2026-27 (D-004); add API-Football team ids to the team file.
- **Exit check:** coverage report generated from Supabase; both providers answer.

## Phase 2 — Statistical engine & backtest ✅
**Goal:** numbers we can defend, measured on matches the models never saw.
- Three models: league-frequency baseline, Elo, Dixon-Coles (penaltyblog).
- Outputs: home/draw/away, goal totals, both teams to score, scorelines.
- Walk-forward backtest: before each matchday, train only on earlier matches.
- Scores: Brier, log loss, RPS, calibration; every model vs the baseline.
- **Exit check:** ≥300 held-out matches scored; `reports/evaluation_*.md` regenerates
  identically from one command; probabilities always valid; leakage tests pass.

## Phase 3 — Live data & live forecasts 🟡 running (live since 12 Dec)
**Goal:** Soren knows what is happening this season and forecasts upcoming matches.
- ✅ Current-season fixtures and results from the free FPL feed (D-010/D-011) — built
  early on 12 Dec; fills the 90 missing results.
- Second free source for checking scores (D-009); injuries/lineups from a free source or
  the research agents.
- Results resolution: finished / postponed / abandoned / cancelled.
- Live forecasts stored before kickoff; abstain when data is stale or incomplete (D-003).
- **Exit check:** forecasts for the next matchday stored before kickoff; last matchday
  resolved and scored automatically.

## Phase 4 — Research agents
**Goal:** evidence on what the numbers can't see (injuries, managers, rotation).
- Pick one search-enabled LLM after checking current models and prices (D-007).
- Scout finds sourced facts → Skeptic challenges them → Synthesis writes the report.
- Every claim has a source URL and time; web text is treated as untrusted.
- Research does **not** change probabilities (separate, measured later as an experiment).
- Daily AI spending cap enforced in code.
- **Exit check:** a sourced report per fixture; spend logged and under the cap.

## Phase 5 — Telegram & automation
**Goal:** Soren delivers on its own, to allowed people only.
- Private bot: `/today /match /report /performance /history /sources /status`.
- Only allowlisted Telegram user ids get answers.
- Scheduled jobs: fixture sync, research, forecast publication, result sync, evaluation.
- Daily briefing + resolved-forecast summaries.
- **Exit check:** one full day runs without anyone touching it.

## Phase 6 — End-to-end test & private beta
- Full dry run on a real matchday; check timestamps, sources, access control, costs.
- Write `docs/OPERATIONS.md` (runbook, monthly costs) and final evaluation report.
- Dan invites 2–3 testers.
- **Exit check:** the brief's definition of success, met on Matchday 16.

## Phase 7 — Optional: Polymarket (read-only)
- Discover Premier League markets, store prices separately, match settlement rules.
- No trading, wallets or deposits — ever.

## Out of scope for V0.1
Mobile app, website, payments, tokens, wallets, wagering, live in-game forecasts, other
leagues (config-ready, not enabled), multi-agent swarms, SportyBet integration.

---

## Document map

| File | Purpose | Updated |
|---|---|---|
| `README.md` | Front door: what Soren is, links, commands | when commands change |
| `docs/BRIEF.md` | Founding brief — the scope source of truth | only via decisions |
| `PLAN.md` | This plan: phases, owners, exit checks | when the plan changes |
| `TASKS.md` | Checklist of every task, ticked as done | every session |
| `NOTES.md` | Running log of what we did, found and decided, by date | every session |
| `STATUS.md` | One-screen "where are we right now" | every session |
| `DECISIONS.md` | Proposals and approvals (only approved entries count) | when deciding |
| `ARCHITECTURE.md` | How the system is built | when design changes |
| `METHODOLOGY.md` | How the data/models/evaluation work, honestly | each phase |
| `AGENTS.md` | Rules for AI agents working in the repo | rarely |
| `docs/SETUP.md` | Setting up accounts, secrets, local dev | Phase 1b |
| `docs/data-audit.md` | Problems found in source data | when data changes |
| `docs/PROVIDERS.md` | Each data provider: access, limits, licence, quirks | Phase 1b, 3 |
| `docs/SECURITY.md` | Secrets, access, budgets, threat notes | each phase |
| `docs/EVALUATION.md` | How forecasts are scored and reported | Phase 2 |
| `docs/RESEARCH.md` | Research agents: roles, sources, safety, budget | Phase 4 |
| `docs/TELEGRAM.md` | Bot commands, access control, message formats | Phase 5 |
| `docs/OPERATIONS.md` | Runbook: schedules, failures, costs | Phase 5–6 |
| `reports/*.md` | Generated from data (coverage, evaluation) — never hand-edited | by commands |

# Soren — Architecture

_Intelligence in play._ Soren is a football research and forecasting system: it collects
reliable data, produces statistically grounded probabilities, researches evidence, stores
immutable forecasts and scores itself after outcomes resolve. It is **not** a tipster,
bookmaker or wagering system.

## Layers

```
 GitHub Actions — scheduled + manual. The repo is public, so minutes are free.
 ┌───────────────────────────────────────────────────────────────────────────────────┐
 │ 1 Data            2 Quant             3 Research (P4)       4 Verification       │
 │ FPL (live)   ──►  league-frequency ─► Scout → Skeptic →     health checks,       │
 │ fd.co.uk (2nd)    Elo (ordered logit) Synthesis             abstention, number   │
 │ OpenFootball      Dixon–Coles         (no probabilities)    grounding gate       │
 │ (history)         (penaltyblog)                                                  │
 │        │                 │                    │                     │            │
 │        ▼                 ▼                    ▼                     ▼            │
 │ 5 Memory: Supabase Postgres, schema `soren` (append-only ledger, observations)    │
 │        │                                                                          │
 │        ▼                                                                          │
 │ 6 Distribution: CLI + Markdown reports (now) · Telegram bot (MVP, see BUILD_PLAN) │
 └───────────────────────────────────────────────────────────────────────────────────┘
 Resolved outcomes → evaluations → reports. Published forecasts never change.
```

The LLM is never responsible for probabilities. Statistics come first. Research is stored
separately and may only affect probabilities as an evaluated experimental variant.
Patterns taken from the reference projects are listed in `research/` (Aeon: scheduler
catch-up and Telegram allowlist; Orric: "not assessed is never safe"; SumukhaK: number
grounding; The Open Model: experiment log and freshness checks).

## Status by layer (as of 2026-12-12)

| Layer | Module | State |
|---|---|---|
| 1 Data | `providers/openfootball.py`, `jobs/ingest_history.py` | **Built**: 17 EPL seasons |
| 1 Data | `providers/fpl.py`, `jobs/ingest_current.py` | **Built**: current season (D-011), synced twice a day by `sync-current` |
| 1 Data | `providers/football_data_uk.py`, `jobs/confirm_results.py` | **Built**: second results source (D-009); disagreements fail the health check |
| 1 Data | `providers/api_football.py`, `providers/football_data.py` | Access check only; not used (D-010) |
| 2 Quant | `soren/models/` (frequency, elo, dixon_coles), `soren/evaluation/` | **Built** (Phase 2); walk-forward backtest in `reports/evaluation_en.1.md` |
| 2 Quant | `soren/live/forecast.py`, `soren/live/resolve.py` | **Built** (Phase 3): live forecasts before kickoff, automatic scoring |
| 3 Research | `soren/research/` | Not started (Phase 4; needs D-007 and a free LLM) |
| 4 Verification | `soren/ops/health.py`, `.github/actions/alert` | **Built** (D-015): health check plus GitHub-issue alerts |
| 5 Memory | `migrations/0001-0003`, `soren/ops/backup.py` | **Built**: ledger with DB-enforced immutability; weekly verified backup |
| 6 Distribution | `soren/cli.py`, `soren/reports/` | CLI and reports built. **Telegram: proposed MVP (D-017)** |

## Target components for the MVP (proposed, D-017, not built)

| Component | Where | Notes |
|---|---|---|
| `soren/telegram/` | Python, no LLM | Thin Bot API client (httpx, `sendMessage`, `getUpdates`); command parsing; replies rendered only from DB queries |
| `telegram_state` (new migration `0004`) | Postgres | Update offset, allowlisted user ids, sent-message log (so nothing is sent twice) |
| `telegram-poll.yml` | GitHub Actions | Every ~10 min with debt-style catch-up. Answers `/today /match /performance /status /sources` |
| Briefing step | in `sync-current` | After the morning run: today's fixtures with probabilities, and yesterday's scored results. Behind `TELEGRAM_ENABLED` (off by default) |
| Allowlist | GitHub secret `TELEGRAM_ALLOWED_USER_IDS` | Checks the **user** id, not only the chat. Unknown users get no answer |

## Key design rules

1. **Canonical identities.** Teams have permanent slug ids (`manchester-united`). Every
   provider name/id maps through an explicit alias in `config/teams/<competition>.toml`
   and the `provider_mappings` table. Unknown names stop ingestion — no fuzzy matching.
2. **Configuration, not code, enables leagues.** `config/competitions.toml` + a team file.
3. **Raw payloads are kept.** `source_snapshots` stores each provider payload
   content-addressed (SHA-256) with first/last retrieval time and the provider's own
   timestamp when one exists (NULL = unknown, never guessed).
4. **Every provider statement is an observation.** `fixture_observations` keeps what each
   provider said per snapshot, enabling cross-provider verification and correction history.
5. **Data-quality issues are first-class.** Repairs, rejections and flags are logged in
   `data_quality_issues` with original and corrected values.
6. **A missing result is not a result.** A fixture past kickoff without a reported score is
   `result_unavailable`, never "scheduled" and never scored.
7. **The ledger is append-only, enforced by Postgres** (see `migrations/0002`):
   no UPDATE/DELETE/TRUNCATE on forecasts, resolutions, evaluations; live forecasts are
   timestamped by the database clock and rejected at/after kickoff; backtest forecasts
   must declare a training cutoff strictly before kickoff; probabilities must sum to 1;
   revisions must chain.
8. **Idempotent jobs, one at a time.** Re-running any job is safe. A partial unique index
   allows only one `running` row per job (works through Supabase's connection pooler,
   unlike advisory locks), backed by GitHub Actions `concurrency` groups. Runs killed
   mid-way are reaped as `stale`.
9. **Budgets are hard stops.** Every request attempt (including retries) counts against a
   per-provider daily budget seeded from the `api_requests` table.
10. **Least privilege.** Tables live in schema `soren` (not exposed by Supabase's REST API),
    RLS is on everywhere with a policy only for `soren_app`, which cannot delete anything
    and can only insert/select ledger rows. Secrets live in env vars / GitHub Secrets.

## Data flow

```
soren ingest history                     (manual; OpenFootball → fixtures, observations)
sync-current (07:17 and 22:47 UTC):
  ingest current (FPL) → ingest confirm (football-data.co.uk) → resolve → forecast live
  → report live → coverage → health → alert or close alert
backup (Sundays 03:23 UTC): export → verify → artifact (90 days) → health → alert
```
Every job: `agent_runs` row (only one running at a time), HTTP retries, a per-provider
daily budget logged in `api_requests`, and a single transaction per batch.

## Database tables

Foundation (`0001`): competitions, seasons, teams, provider_mappings, source_snapshots,
fixtures, fixture_observations, data_quality_issues, agent_runs, api_requests.
Ledger (`0002`): model_versions, forecasts, resolutions, evaluations.
Proposed next: `telegram_state` (D-017), `market_odds` (D-016, evaluation only).
Later phases: research_runs, evidence (with the time it was seen), ai_usage.

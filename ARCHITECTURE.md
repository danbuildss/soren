# Soren — Architecture

_Intelligence in play._ Soren is a football research and forecasting system: it collects
reliable data, produces statistically grounded probabilities, researches evidence, stores
immutable forecasts and scores itself after outcomes resolve. It is **not** a tipster,
bookmaker or wagering system.

## Layers

```
            ┌──────────────────────────── GitHub Actions (scheduled + manual) ─────────────┐
            │                                                                              │
 Providers  │  1 Data engine        2 Quant engine       3 Research          4 Verification │
 ─────────► │  providers/*  ──►  models/* (Phase 2) ──► research/* (P4) ──► skeptic/gates   │
 OpenFootball│  identity.py        league-freq, Elo,     Scout → Skeptic →   abstain rules   │
 API-Football│  records.py         Dixon-Coles           Synthesis                         │
 FD.org      │        │                  │                    │                  │        │
            │        ▼                  ▼                    ▼                  ▼        │
            │  5 Memory: Supabase Postgres, schema `soren` (append-only ledger)            │
            │        │                                                                     │
            │        ▼                                                                     │
            │  6 Distribution: Telegram bot (P5), CLI (now)                               │
            └──────────────────────────────────────────────────────────────────────────────┘
   Resolved outcomes → evaluations → model reports. Published forecasts never change.
```

The LLM is never responsible for probabilities. Statistics come first; research is stored
separately and may only affect probabilities as an evaluated experimental variant.

## Status by layer

| Layer | Module | State |
|---|---|---|
| 1 Data engine | `soren/providers/openfootball.py`, `identity.py`, `http.py`, `jobs/ingest_history.py` | **Built (Phase 1)** — historical pipeline live-tested |
| 1 Data engine | `providers/fpl.py`, `jobs/ingest_current.py` | **Built** — current season from the free FPL feed (D-011), cross-checked against OpenFootball |
| 1 Data engine | `providers/api_football.py`, `providers/football_data.py` | Access check only; not used for live data (D-010) |
| 2 Quant engine | `soren/models/` | Phase 2 |
| 3–4 Research/verification | `soren/research/` | Phase 4 |
| 5 Memory | `migrations/0001-0003` | **Built** — foundation + ledger with DB-enforced immutability |
| 6 Distribution | `soren/cli.py` | CLI built; Telegram in Phase 5 |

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

## Data flow (Phase 1)

```
soren ingest history
  └─ job_run (agent_runs row; refuses duplicates)
       └─ per season: HTTP GET (retries, budget, request log → api_requests)
            → parse_season (pure, validated, issues logged)
            → one transaction: source_snapshot + fixtures upsert + observations + issues
```

## Database tables

Foundation (`0001`): competitions, seasons, teams, provider_mappings, source_snapshots,
fixtures, fixture_observations, data_quality_issues, agent_runs, api_requests.
Ledger (`0002`): model_versions, forecasts, resolutions, evaluations.
Later phases add: team_ratings, research_runs, evidence, market_snapshots, allowed_users,
ai_usage.

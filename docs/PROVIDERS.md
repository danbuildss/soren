# Data providers

| Provider | Role | Access | Licence / terms | Verified |
|---|---|---|---|---|
| OpenFootball (`football.json`) | Historical results (training) | Public raw files, no key | CC0 1.0 | ✅ 2026-12-12 — 17 EPL seasons downloaded |
| API-Football (API-Sports v3) | ~~Live data~~ — not used (D-010) | Key in `x-apisports-key` header | Commercial plans | ✅ key works 2026-12-12, but Free plan refuses the current season |
| Football-Data.org v4 | Independent check of fixtures and scores | Token in `X-Auth-Token` header | Free tier (10 req/min per its site) | ⏸ Paused — browser safety warning at sign-up (D-009) |
| Fantasy Premier League feed | **Current-season fixtures and results (D-011)** | Public, no key | Undocumented; re-check terms before commercial use | ✅ 2026-12-12 — 380 fixtures, 140 finished with scores |
| Polymarket (Gamma/CLOB) | Optional market comparison, read-only | Public | — | Phase 7 |

## OpenFootball
- URL pattern: `https://raw.githubusercontent.com/openfootball/football.json/master/<season>/en.1.json`
- Updates the current season daily around 05:00 UTC (per its README), but the 2026-27
  file currently stops at Matchday 5. Use for history only.
- Quirks: see `docs/data-audit.md`.

## API-Football
- Base URL `https://v3.football.api-sports.io`; EPL league id 39 (to confirm live).
- Reports many errors inside HTTP 200 responses (`errors` field) — handled.
- Plan/coverage of the 2026-27 season on the free plan: **unverified** (D-004).
- Soren's daily budget: `API_FOOTBALL_DAILY_BUDGET` (default 90).

## Football-Data.org
- Base URL `https://api.football-data.org/v4`; EPL code `PL` (to confirm live).

## Fantasy Premier League feed (current season)
- `https://fantasy.premierleague.com/api/bootstrap-static/` (teams) and `/api/fixtures/`.
- Kickoff times are UTC. Only `finished: true` with integer scores is a result; live and
  provisional scores are ignored.
- Team ids change every season, so teams are mapped by **name** (`fpl` aliases in
  `config/teams/en.1.toml`). Only the teams part of bootstrap-static is stored (~1.5 MB of
  player data is not).
- If the feed rolls over to a new season, dates fall outside the season window and the sync
  stops with an error instead of mixing seasons.
- Synced by the `sync-current` workflow twice a day.


# Data providers

| Provider | Role | Access | Licence / terms | Verified |
|---|---|---|---|---|
| OpenFootball (`football.json`) | Historical results (training) | Public raw files, no key | CC0 1.0 | ✅ 2026-12-12 — 17 EPL seasons downloaded |
| API-Football (API-Sports v3) | Live fixtures, results, standings, injuries, lineups | Key in `x-apisports-key` header | Commercial plans | ❌ Not yet — no key; check with `providers-check` |
| Football-Data.org v4 | Independent check of fixtures and scores | Token in `X-Auth-Token` header | Free tier (10 req/min per its site) | ❌ Not yet |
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

_To be completed in Phase 1b with live results from `providers-check`._

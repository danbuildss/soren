# Data providers

| Provider | Role | Access | Licence / terms | Verified |
|---|---|---|---|---|
| OpenFootball (`football.json`) | Historical results (training) | Public raw files, no key | CC0 1.0 | ✅ 2026-12-12 — 17 EPL seasons downloaded |
| API-Football (API-Sports v3) | ~~Live data~~ — not used (D-010) | Key in `x-apisports-key` header | Commercial plans | ✅ key works 2026-12-12, but Free plan refuses the current season |
| football-data.co.uk CSVs | **Second results source — confirms scores (D-009)** | Public CSV, no key | Check site terms before commercial use (research use) | ✅ 2026-12-12 — 140 results, latest 6 Dec, 20 teams |
| Football-Data.org v4 | Independent check of fixtures and scores | Token in `X-Auth-Token` header | Free tier (10 req/min per its site) | ⏸ Paused — browser safety warning at sign-up (D-009) |
| Fantasy Premier League feed | **Current-season fixtures and results (D-011)** | Public, no key | Undocumented; re-check terms before commercial use | ✅ 2026-12-12 — 380 fixtures, 140 finished with scores |
| Polymarket (Gamma/CLOB) | Market comparison, read-only (D-023) | Public | `POLYMARKET_DAILY_BUDGET` (500) | Collector built (D-023); past prices read-back (D-024) |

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
- Kickoff times are UTC. `finished: true` with integer scores is a result. A
  `finished_provisional` score (90+ minutes) is used only once kickoff is more than
  6 hours old, flagged `provisional_result_used`, and corrected if FPL later changes it
  (D-022). Live scores are ignored.
- Team ids change every season, so teams are mapped by **name** (`fpl` aliases in
  `config/teams/en.1.toml`). Only the teams part of bootstrap-static is stored (~1.5 MB of
  player data is not).
- If the feed rolls over to a new season, dates fall outside the season window and the sync
  stops with an error instead of mixing seasons.
- Synced by the `sync-current` workflow twice a day.


## Second free results source — options for D-009 (researched 2026-12-12; Dan chose football-data.co.uk)

The job is to **confirm** final scores that FPL already gave us. Speed doesn't matter;
honesty and reliability do. A score confirmed by two independent sources is labelled
"confirmed"; until then it stays "single source (FPL)".

| Option | Key? | Strengths | Weaknesses | Verdict |
|---|---|---|---|---|
| **football-data.co.uk** season CSVs | No | Free, long-running and widely used in football-forecasting research; one simple CSV per season (`/mmz4281/2627/E0.csv`) | Update timing not stated by the site; one third party says weekly after each round. Terms: datasets built on it describe "educational and research" use, so read the site's own terms before any commercial use. | **Recommended**, if the probe below works |
| OpenFootball (already used) | No | Already built in; public domain | This season it stops at Matchday 5, so it can't confirm recent games | Keep as a third voice |
| API-Ninjas football | Free sign-up key | Free plan said to cover current-season results | Needs an account; coverage and limits unverified | Backup option |
| OpenLigaDB | No | Free community API, no account | Mainly German football; Premier League freshness unverified | Not recommended |
| Football-Data.org | Free token | Established API | Paused by Dan (browser safety warning at sign-up) | Paused |

**Probe:** `providers-check` now downloads the football-data.co.uk 2026-27 CSV and
reports how many results it holds, the latest result date, and any team names Soren
can't map yet. It reads only and stores nothing. Team-name aliases are added only after
the real names have been seen, never guessed.

**If chosen:** confirmations go in a new append-only record. Existing resolutions are
never edited. Reports then show "confirmed by two sources" for each match.

Sources consulted (third-party descriptions; treat as leads, not facts):
[Datahub EPL dataset](https://datahub.io/core/english-premier-league),
[PremPredict manual](https://p0bs.r-universe.dev/PremPredict/doc/manual.html),
[Apify football-data-uk scraper notes](https://apify.com/crawlergang/football-data-uk-scraper.md),
[API-Ninjas Premier League](https://api-ninjas.com/api/premier-league),
[OpenLigaDB listing](https://freeapihub.com/apis/openligadb-api).

## football-data.co.uk (chosen, D-009)
- URL pattern: `https://www.football-data.co.uk/mmz4281/<yyYY>/E0.csv`, for example
  `2627` for 2026-27. It redirects to the bare domain, over HTTPS.
- Lists played matches only, updated about weekly. Soren downloads it in every
  `sync-current` run (up to 8 requests a day; budget 40 a day, which also covers the one-off load of past seasons' odds, D-016).
- Stored: Date, Time, teams, full-time and half-time goals. Betting-odds columns are
  never stored.
- Rows become `fixture_observations` only. Fixtures, kickoffs and scores always come from
  FPL.
- Team names are mapped by exact name (`football_data_uk` aliases). They were observed
  for the 20 current clubs; names from older seasons are not mapped yet.

## Polymarket (read-only, D-023)
- Gamma `/events?series_id=10188` (EPL series, from `/sports` code `epl`) lists match
  events titled `Home FC vs. Away FC`; side events add " - More Markets" or
  " - First Team to Score" and are ignored.
- Each match event has three `moneyline` markets (home win, draw, away win), each a
  Yes/No market; the "Yes" token's CLOB `/book` gives the prices.
- Team names are matched exactly (`polymarket` aliases in `config/teams/en.1.toml`).
- Fees as published (2026-12-13): `sports_fees_v3`, rate 0.05, taker only.
- Cancellation rule (as published 2026-12-13): a match not started within about two days
  resolves the team markets "No" and the draw market "Yes"; such matches are excluded
  from comparisons.
- CLOB `/prices-history` was retired on 2026-12-11 (HTTP 410). Past prices come from the
  Data API v2 instead (D-024): `data-api.polymarket.com/v2/prices-history?token_id=…&as_of=<unix>`
  returns the last point at or before `as_of`. History starts 15 Aug 2025; points are
  1 minute apart for the last week, 5 minutes for weeks, 3 hours for last season
  (probe run 49168278924, 2026-12-13). A point is used only if its time bucket ended
  before the listed start, so no in-play or settled price is used.
- Older (2025-26) event titles have no "FC" ("Liverpool vs. Bournemouth"); those short
  names are added as aliases only once seen in the API. `soren polymarket backfill` lists
  every name it could not map. Budget: `POLYMARKET_HISTORY_DAILY_BUDGET` (8000).

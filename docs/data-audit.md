# Data audit — OpenFootball `en.1` (audited 2026-12-12)

Method: downloaded every `en.1.json` from 2010-11 to 2026-27 from
`raw.githubusercontent.com/openfootball/football.json/master/` and profiled structure,
names, dates and scores. The checks below are now automated in `parse_season` and
re-run on every ingest; results land in `data_quality_issues`.

| # | Finding | Seasons | Handling |
|---|---|---|---|
| 1 | Licence is CC0 1.0 (public domain) | all | OK for commercial/AI use |
| 2 | 17 season files, 380 fixtures each, 20 teams each | 2010-11..2026-27 | — |
| 3 | 56 distinct team-name spellings for 42 clubs (e.g. `Aston Villa` vs `Aston Villa FC`) | all | explicit aliases in `config/teams/en.1.toml`; unknown names stop ingest |
| 4 | Matchdays 32–38 dated **2019-07-xx instead of 2020-07-xx** (66 matches) | 2019-20 | repaired +1 year by rule (date before season start, round > 1, shifted date within 400 days); logged as `date_year_shift` |
| 5 | Three score encodings: `{"ft","ht"}`, `{"ft"}` only (0-0s, older), bare list `[h,a]` (0-0s, 2025-26+) | all | all parsed as full-time; list/ft-only have no half-time |
| 6 | Half-time missing for 413 of 6,130 finished matches (every 0-0) | all | stored as NULL |
| 7 | **2026-27 has results only through Matchday 5 (2026-09-20).** Matchdays 6–14 (90 matches) are past kickoff with no score | 2026-27 | marked `result_unavailable`; **current-season results must come from API-Football** |
| 8 | Result rates are plausible: home wins 36–49% by season, 2020-21 (empty stadiums) lowest of the complete seasons at 37.9%, 2023-24 highest scoring at 3.28 goals/match | all | sanity check only; cross-provider verification comes in Phase 3 |

Not yet verified: individual scores against a second provider. Football-Data.org
cross-checks are planned once a token is available (Phase 3).

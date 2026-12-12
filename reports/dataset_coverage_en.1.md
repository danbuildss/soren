# Dataset coverage — en.1

_Generated 2026-12-12 12:29 UTC from the Soren database (OpenFootball source). This file is produced by `soren report coverage`; do not edit by hand._

- Seasons: **17**
- Fixtures: **6460** — finished (score from source, not yet cross-verified): **6130**, scheduled: 240, kickoff passed but no result at source: 90
- Half-time score present: 5717 of 6130 finished
- Kickoff time present: 6460 of 6460

| season | fixtures | finished | scheduled | result_unavailable | with_ht | with_time | first_date | last_date |
|---|---|---|---|---|---|---|---|---|
| 2010-11 | 380 | 380 | 0 | 0 | 355 | 380 | 2010-08-14 | 2011-05-22 |
| 2011-12 | 380 | 380 | 0 | 0 | 353 | 380 | 2011-08-13 | 2012-05-13 |
| 2012-13 | 380 | 380 | 0 | 0 | 345 | 380 | 2012-08-18 | 2013-05-19 |
| 2013-14 | 380 | 380 | 0 | 0 | 353 | 380 | 2013-08-17 | 2014-05-11 |
| 2014-15 | 380 | 380 | 0 | 0 | 349 | 380 | 2014-08-16 | 2015-05-24 |
| 2015-16 | 380 | 380 | 0 | 0 | 348 | 380 | 2015-08-08 | 2016-05-17 |
| 2016-17 | 380 | 380 | 0 | 0 | 353 | 380 | 2016-08-13 | 2017-05-21 |
| 2017-18 | 380 | 380 | 0 | 0 | 348 | 380 | 2017-08-11 | 2018-05-13 |
| 2018-19 | 380 | 380 | 0 | 0 | 358 | 380 | 2018-08-10 | 2019-05-12 |
| 2019-20 | 380 | 380 | 0 | 0 | 359 | 380 | 2019-08-09 | 2020-07-26 |
| 2020-21 | 380 | 380 | 0 | 0 | 350 | 380 | 2020-09-12 | 2021-05-23 |
| 2021-22 | 380 | 380 | 0 | 0 | 358 | 380 | 2021-08-13 | 2022-05-22 |
| 2022-23 | 380 | 380 | 0 | 0 | 357 | 380 | 2022-08-05 | 2023-05-28 |
| 2023-24 | 380 | 380 | 0 | 0 | 369 | 380 | 2023-08-11 | 2024-05-19 |
| 2024-25 | 380 | 380 | 0 | 0 | 364 | 380 | 2024-08-16 | 2025-05-25 |
| 2025-26 | 380 | 380 | 0 | 0 | 353 | 380 | 2025-08-15 | 2026-05-24 |
| 2026-27 | 380 | 50 | 240 | 90 | 45 | 380 | 2026-08-21 | 2027-05-30 |

## Data-quality issues

| season | code | action | count | example |
|---|---|---|---|---|
| 2019-20 | date_year_shift | repaired | 66 | Matchday 32 dated 2019-07-01 precedes season start 2019-08-09; shifted +1 year to 2020-07-01 |
| 2026-27 | results_missing | flagged | 1 | 90 fixtures have passed kickoff (as of 2026-12-12T12:26:51.832168+00:00) but the source has no result; they are not used as results |

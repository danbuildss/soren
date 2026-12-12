# Backtest evaluation — en.1

_Generated 2026-12-12 15:05 UTC from the Soren database (finished matches only). All numbers are computed by `soren backtest run`; none are typed by hand._

Lower is better for every score. Brier is 0–2, RPS is 0–1, log loss is in nats. ECE = expected calibration error (gap between forecast and observed frequency).

## Set-up

- Held-out seasons: 2014-15, 2015-16, 2016-17, 2017-18, 2018-19, 2019-20, 2020-21, 2021-22, 2022-23, 2023-24, 2024-25, 2025-26, 2026-27
- Held-out finished matches: **4700** in 429 weekly blocks; each block is forecast by models refitted only on results known before the block started.
- Matches every model forecast (the fair comparison set): **4575**

## Coverage and abstention

| Model | Forecast | Abstained | Coverage | Abstain reasons |
|---|--:|--:|--:|---|
| `league-frequency@0.1.0+666a2739` | 4700 | 0 | 100.0% | — |
| `elo@0.1.0+494e8116` | 4700 | 0 | 100.0% | — |
| `dixon-coles@0.1.0+d1222401` | 4575 | 125 | 97.3% | fewer than 6 recent matches (125) |

## Scores on the common set (4575 matches)

| Model | RPS | Brier | Log loss | ECE |
|---|--:|--:|--:|--:|
| `league-frequency@0.1.0+666a2739` | 0.2324 | 0.6458 | 1.0674 | 0.0057 |
| `elo@0.1.0+494e8116` | 0.2012 | 0.5813 | 0.9781 | 0.0051 |
| `dixon-coles@0.1.0+d1222401` | 0.2004 | 0.5801 | 0.9766 | 0.0116 |
| uniform (1/3 each — reference only) | 0.2383 | 0.6667 | 1.0986 | — |

Observed outcomes on this set: home 44.4%, draw 23.7%, away 31.9%.

## Better than the baseline?

Mean per-match RPS difference against the league-frequency baseline, with a 95% paired bootstrap interval. Negative = better than the baseline. If the interval crosses 0 the difference is not clear.

| Model | RPS difference | 95% interval | Verdict |
|---|--:|---|---|
| `elo@0.1.0+494e8116` | -0.0312 | [-0.0350, -0.0274] | better |
| `dixon-coles@0.1.0+d1222401` | -0.0319 | [-0.0358, -0.0280] | better |

## RPS by season (common set)

| Season | Matches | `league-frequency@0.1.0` | `elo@0.1.0` | `dixon-coles@0.1.0` |
|---|--:|--:|--:|--:|
| 2014-15 | 368 | 0.2306 | 0.2040 | 0.2020 |
| 2015-16 | 368 | 0.2286 | 0.2094 | 0.2117 |
| 2016-17 | 374 | 0.2282 | 0.1908 | 0.1915 |
| 2017-18 | 368 | 0.2267 | 0.1908 | 0.1905 |
| 2018-19 | 362 | 0.2389 | 0.1918 | 0.1881 |
| 2019-20 | 362 | 0.2305 | 0.2005 | 0.1974 |
| 2020-21 | 374 | 0.2431 | 0.2207 | 0.2165 |
| 2021-22 | 374 | 0.2354 | 0.1953 | 0.1944 |
| 2022-23 | 374 | 0.2307 | 0.2039 | 0.2111 |
| 2023-24 | 374 | 0.2340 | 0.1926 | 0.1896 |
| 2024-25 | 374 | 0.2365 | 0.2043 | 0.2035 |
| 2025-26 | 374 | 0.2282 | 0.2080 | 0.2076 |
| 2026-27 | 129 | 0.2233 | 0.2065 | 0.2033 |

## Goal markets (common set)

Observed: over 2.5 goals 53.9%, both teams scored 52.5%.

| Model | Over 2.5 Brier | BTTS Brier |
|---|--:|--:|
| `league-frequency@0.1.0+666a2739` | 0.2486 | 0.2493 |
| `dixon-coles@0.1.0+d1222401` | 0.2474 | 0.2502 |

## Calibration (common set, all three outcomes pooled)

**`league-frequency@0.1.0+666a2739`**

| Forecast bin | n | Mean forecast | Observed |
|---|--:|--:|--:|
| 0.2–0.3 | 5632 | 0.246 | 0.253 |
| 0.3–0.4 | 3518 | 0.324 | 0.318 |
| 0.4–0.5 | 4575 | 0.448 | 0.444 |

**`elo@0.1.0+494e8116`**

| Forecast bin | n | Mean forecast | Observed |
|---|--:|--:|--:|
| 0.0–0.1 | 496 | 0.075 | 0.091 |
| 0.1–0.2 | 2237 | 0.157 | 0.160 |
| 0.2–0.3 | 5326 | 0.255 | 0.255 |
| 0.3–0.4 | 1757 | 0.349 | 0.353 |
| 0.4–0.5 | 1419 | 0.449 | 0.456 |
| 0.5–0.6 | 1121 | 0.547 | 0.535 |
| 0.6–0.7 | 727 | 0.648 | 0.644 |
| 0.7–0.8 | 466 | 0.745 | 0.708 |
| 0.8–0.9 | 165 | 0.838 | 0.861 |
| 0.9–1.0 | 11 | 0.921 | 0.909 |

**`dixon-coles@0.1.0+d1222401`**

| Forecast bin | n | Mean forecast | Observed |
|---|--:|--:|--:|
| 0.0–0.1 | 516 | 0.069 | 0.087 |
| 0.1–0.2 | 2115 | 0.159 | 0.150 |
| 0.2–0.3 | 5101 | 0.251 | 0.262 |
| 0.3–0.4 | 2071 | 0.345 | 0.332 |
| 0.4–0.5 | 1470 | 0.448 | 0.429 |
| 0.5–0.6 | 1100 | 0.545 | 0.543 |
| 0.6–0.7 | 757 | 0.647 | 0.659 |
| 0.7–0.8 | 424 | 0.746 | 0.750 |
| 0.8–0.9 | 150 | 0.837 | 0.847 |
| 0.9–1.0 | 21 | 0.922 | 0.857 |

## Model parameters

- `league-frequency@0.1.0+666a2739`: `{'window_days': 1095}`
- `elo@0.1.0+494e8116`: `{'k': 20.0, 'home_adv': 60.0, 'regress': 0.2, 'burn_in_seasons': 2, 'mapping_seasons': 4, 'min_mapping_matches': 200}`
- `dixon-coles@0.1.0+d1222401`: `{'window_days': 1095, 'xi': 0.0018, 'min_team_matches': 6, 'max_goals': 15, 'penaltyblog': '1.13.2'}`


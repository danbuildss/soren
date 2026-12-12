# Licence review

_As of 2026-12-12._ The licences were read from each repository's licence file at the
commit we cloned. **This is an engineering review, not legal advice.** Before any
commercial launch, a lawyer should check the data terms.

**Soren's default rule:**
- Reuse **ideas and published maths** freely.
- Copy **code** only from MIT, Apache-2.0 or BSD-style projects, keeping their notice.
- Use **data** only where its terms allow it.

## Code
| Project | Licence (verified file) | Can Soren copy code? | Conditions | Plan |
|---|---|---|---|---|
| penaltyblog | MIT (`LICENCE`, © 2021 Martin Eastwood) | Yes | Keep the copyright notice | **Already a dependency** (installed, not copied). Its `betting` and `backtest` modules are not used |
| The Open Model | MIT (`LICENSE`, © 2026 The Open Model) | Yes | Keep the notice | Ideas only so far: the Dixon–Coles τ is a published formula we already have via penaltyblog. Nothing copied |
| World Cup 2026 model | MIT (© 2026 Cup26 AI) | Yes | Keep the notice | Ideas only |
| Aeon (`aeonfun/aeon`, `aaronjmars/aeon-agent`) | MIT (© 2026 Aeon Inc; aeon-agent `package.json`: MIT) | Yes | Keep the notice | Patterns only (catch-up scheduler, Telegram allowlist). If `cron-due.sh` is ported, keep its notice |
| Orric (`danbuildss/orric-aeon`) | MIT | Yes (Dan's own) | — | Rules and patterns |
| Samatuly football-predictor | MIT. `NOTICE.md` lists third-party parts, some "not specified" | Yes for its own code; **not** the parts it marks "not specified" | Keep the notice | Ideas only |
| SumukhaK football-intelligence-platform | MIT | Yes | Keep the notice | Grounding-check idea; any port keeps the notice |
| soccerdata | Apache-2.0 | Yes | Keep the notice and NOTICE file; state changes | Not planned (the sites it scrapes have restrictive terms) |
| **MiroShark** | **AGPL-3.0** | **No** | Copying would make Soren AGPL, including the duty to share source with network users | **Ideas only. No code.** |
| **yukunai/football-predictor** | **No licence file** → all rights reserved | **No** | — | Ideas only |
| Polymarket/agent-skills | **No licence file found** | **No** | — | Read for the shape of public endpoints only; Soren talks to the public API directly |
| openfootball/awesome-football | No licence file found | n/a (a list of links) | — | Reference only |
| codebyollie/forecast-agents | Not reachable | — | — | — |

## Data
| Source | Terms (as found) | Soren use |
|---|---|---|
| OpenFootball `football.json` | CC0 / public domain | Training history ✅ |
| FPL feed | Undocumented, no published licence for third-party use | Private research use. **Re-check terms before any public or commercial launch** |
| football-data.co.uk | Free download. Third-party descriptions say "educational and research" use | Private research ✅; re-check before commercial use. D-016 odds would be stored for evaluation only |
| The Open Model forecast data | CC BY 4.0 (README) | Could be used as an outside comparison with credit "The Open Model (theopenmodel.com)". Not planned |
| footballanalytics.pro CSVs (`serayd61/...`) | CC BY 4.0 | Same: outside comparison with credit, if wanted |
| **StatsBomb open data** | StatsBomb Public Data User Agreement (`LICENSE.pdf`): **no redistribution, no commercial exploitation of the data "or any analysis derived from" it**, publications must carry the StatsBomb logo | **Do not use in Soren's product.** Offline personal research only, if ever |
| ClubElo | No licence found in our search | Not used (Soren computes its own Elo) |
| API-Football, Sportmonks | Commercial terms. Footlab says API-Football's licence forbids raw redistribution [C] | Not used (D-010) |
| Polymarket public API | Public read endpoints | Phase 7 read-only, if approved |

## Soren's own licence
The repository is **public** (verified 2026-12-12) but has **no licence file**, so by
default all rights are reserved. Dan decides whether to add one (MIT, Apache-2.0 or
none). Because the repo is public, anything committed (reports, research notes) is
visible to everyone.

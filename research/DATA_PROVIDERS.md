# Data and API infrastructure

_As of 2026-12-12._

**Labels**
- **[V-run]** Verified by Soren's own workflow runs.
- **[V]** Read in code or docs files.
- **[C]** A provider's claim or a search summary.
- **Not checked:** this environment could not reach it.

Soren's rule D-010 applies: **no paid services during testing**. Live operational details
for the providers already in use are in `docs/PROVIDERS.md`.

## In use by Soren
| Provider | Role | Cost / key | Verified | Risks |
|---|---|---|---|---|
| **Fantasy Premier League feed** | Current-season fixtures, kickoffs, results (D-011) | Free, no key | [V-run] 380 fixtures, scores for finished matches (2026-12-12) | Undocumented and unofficial for third parties. Can change without notice. Terms to re-check before any commercial use |
| **football-data.co.uk CSV** | Second source confirming results (D-009). Also holds closing odds (D-016 proposal) | Free, no key | [V-run] 140 results for 2026-27 (2026-12-12) | Updated about weekly. Site terms to be read before any commercial use |
| **OpenFootball `football.json`** | Historical training data | Free, CC0 | [V-run] 17 EPL seasons | Current season stops at Matchday 5; history only |

## Evaluated, not used
| Provider | What it offers | Cost | Status for Soren |
|---|---|---|---|
| **API-Football v3** | Fixtures, lineups, injuries, odds, players | Free plan + paid plans | [V-run] The key works, but **the free plan refuses the current season**. The Open Model's own workflow marks these steps `continue-on-error` "while on the free plan" [V]. Useful only if paid (blocked by D-010) |
| **Football-Data.org v4** | Fixtures and results API | Free tier [C] | Paused by Dan after a browser safety warning at sign-up |
| **Sportmonks** | Commercial API including predictions and xG | Paid plans [C] | Docs site blocked here; not checked. Blocked by D-010 |
| **StatsBomb open data** (`hudl/open-data`) | Event data (passes, shots, 360) | Free, with attribution and conditions in `LICENSE.pdf` [V] | [V] 80 competition-seasons, but the **Premier League has only 2003/04 and 2015/16**. No live use; offline research only |
| **ClubElo** | Daily club Elo ratings, CSV API `http://api.clubelo.com` (plain HTTP) [V in soccerdata code] | Free | The Open Model found it **silently froze** at the start of 2026-27: ratings stopped moving while the dates kept advancing [V, their code comments]. Soren computes its own Elo, so this is not needed. Could serve as an outside cross-check |
| **soccerdata** library | Readers for ClubElo, FBref, Understat, WhoScored, Sofascore and more | Apache-2.0 | Scraping FBref, WhoScored or Sofascore conflicts with those sites' terms. Do not use for production |

## Market data — read-only, informational (Phase 7, optional)
| Provider | Access | Verified | Soren rule |
|---|---|---|---|
| **Polymarket** | Gamma API `https://gamma-api.polymarket.com` (events, markets, sports, tags), Data API and CLOB read endpoints (`/book`, `/price`), all "no auth required" for reads | [V] from `Polymarket/agent-skills/market-data.md` (2026-02-19). docs.polymarket.com not reached | Read-only prices stored as a comparison. **No order, auth, wallet, bridge or CTF code.** The trading parts of agent-skills are ignored |
| **Betting closing odds** (football-data.co.uk) | Already in the free CSV | [V-run] the file is downloaded; odds columns are currently dropped | D-016: evaluation yardstick only, never an input, never shown before kickoff |

## Research and LLM infrastructure (Phase 4, not approved)
| Provider | What it is | Cost | Status |
|---|---|---|---|
| **Exa** | Web search API for agents | Paid, with a free trial allowance [C] | Docs not reached. Free-tier limits to be verified on the day |
| **OpenRouter** | One API in front of many LLMs, some labelled free | Pay-per-token; some models are free with rate limits [C] | Docs not reached. Model names, limits and data-use terms change often; verify on the day |
| **Ollama (local)** | Runs open models on our own machine | Free; needs hardware | Used by SumukhaK's assistant [V]. GitHub's free runners are small, so only small models would run [A] |
| **Grok / xAI** (Dan's idea, D-007) | LLM with access to posts on X | Paid | Blocked by D-010 unless a free tier exists |

**The cheapest research path that respects D-010 [A]:**
1. Start with **no LLM**: templated text built from database numbers only.
2. Add a free LLM later, used only to *summarise sourced evidence*.
3. Every number in its output is checked against the database before sending (see
   `AGENT_ARCHITECTURE.md`).

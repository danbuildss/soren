# SOREN — Founding Engineering Brief

_Received from the founder on 2026-12-12. This is the source of truth for scope; changes
go through `DECISIONS.md`._

**Product:** Soren · **Tagline:** Intelligence in play. · **Release:** V0.1 Private Beta ·
**Target:** December 13, 2026 · **Brand:** existing geometric Soren logo, teal #14B8A6,
carbon black and white.

## Mission
Build an autonomous football intelligence and forecasting system that collects reliable
football data, generates statistically grounded probabilities, conducts evidence-backed
research, challenges its conclusions, stores immutable forecasts and evaluates its own
performance after outcomes resolve.

Soren is a research and forecasting system, not a tipster, bookmaker or autonomous
wagering platform.

## Engineering principles
- Statistical models before LLM reasoning.
- Evidence before conclusions.
- Deterministic calculations wherever possible.
- Never fabricate unavailable data.
- Preserve historical forecasts and their original timestamps.
- All model improvements must be evaluated before deployment.
- Start narrow and ship a complete end-to-end loop.

## Research references
penaltyblog, openfootball/football.json, Hicruben/theopenmodel, MiroShark/MiroShark,
quotient.social (how-it-works, market forecast API), sharppunter.com, clubelo.com,
footlab.ai methodology, API-Football v3 docs, Polymarket/agent-skills, hudl/open-data.
Use as architectural references. Verify licences before reusing code or data.

## Scope
English Premier League initially. Additional leagues enabled through configuration, not
hardcoded logic. Pre-match research and forecasts only.

## Stack
Python 3.12, Penaltyblog, NumPy, SciPy, Pandas, Pydantic, HTTPX, Supabase PostgreSQL,
FastAPI, Telegram Bot API, GitHub Actions, Pytest. One search-enabled LLM API initially;
confirm current model availability, tool support and pricing before implementation.

## Data pipeline
API-Football for current fixtures, results, standings, team statistics, injuries and
lineups. OpenFootball public-domain datasets for historical training data.
Football-Data.org as an optional independent fixture and result verification source.
Canonical competition, team and fixture identities with explicit provider mappings.
Store source timestamps, retrieval timestamps and raw payload references. Caching,
retries, idempotency, pagination, provider quotas and structured failure handling.

## Forecasting
Three statistical models: league-frequency baseline, Elo-based baseline, Dixon-Coles goal
model (use Penaltyblog rather than rebuilding). Structured probabilities for home/draw/
away, goal totals, both teams scoring and scorelines. Validate distributions and numerical
stability. Walk-forward backtesting with strict temporal separation — no future results,
current ratings or post-match facts in historical forecasts. Record model version,
training cutoff, feature availability, generated timestamp and data snapshot references.

## Research
Scout (retrieves credible information), Skeptic (unsupported claims, stale data,
conflicts, unknowns), Synthesis (structured report without invented facts). Keep
statistical probabilities and qualitative research separate initially; test contextual
adjustments as experimental variants. Treat external web content as untrusted data.

## Forecast ledger
Append-only; never overwritten after publication. Revisions allowed before kickoff with
separate timestamps and version references. Reject retrospective forecasts presented as
live. Resolve using verified results. Handle postponed, abandoned and cancelled matches
explicitly.

## Evaluation
Multiclass Brier score, log loss, RPS, calibration, coverage, abstention rate. Compare
against simple historical baselines. Market comparisons only with licensed snapshots,
equivalent outcome definitions and matching timestamps. Report all eligible predictions.
No superiority claims without sufficient out-of-sample evidence.

## Market research
Optional read-only Polymarket adapter; market observations separate from Soren's
probabilities; validate fixture identity and settlement rules. No trading, wagering,
wallets or deposits. No undocumented SportyBet APIs.

## Memory
PostgreSQL for factual memory, evidence, forecasts, resolutions, model versions,
evaluations. Retrieval of relevant previous research and model weaknesses. No automatic
parameter changes after individual matches.

## Telegram
Private allowlisted bot: /today /match /report /performance /history /sources /status.
Scheduled daily briefings and resolved-forecast summaries. Manual CLI fallback for every
critical operation.

## Automation
Scheduled workflows: fixture sync, pre-match research, forecast publication, result sync,
forecast evaluation — with manual triggers, idempotent, no duplicate concurrent runs.
Persist run status, failure reasons, API requests and AI usage.

## Security
Credentials in env vars / GitHub Secrets; least-privilege DB access; restricted Telegram
user IDs; validate external payloads; never expose service-role credentials or private
research; enforce request budgets and daily AI spending limits.

## Required tests
Identity mapping; probability normalisation; deterministic forecasts; temporal leakage
prevention; forecast immutability; research source validation; missing/stale data;
duplicate workflow execution; result resolution; Telegram access control; provider failures.

## Deliverables
Private repo with working forecasting pipeline, migrations, Telegram interface, workflows,
tests, architecture docs and reproducible evaluation report. Target ≥1,000 historical
matches and ≥300 held-out evaluations if data supports it. Document actual coverage,
measured performance, limitations and operating costs (initial budget cap: $30/month).

## Definition of success
Soren independently discovers upcoming fixtures, produces valid probabilities, researches
evidence, publishes a timestamped report through Telegram, resolves the match afterwards
and evaluates its performance without human intervention.

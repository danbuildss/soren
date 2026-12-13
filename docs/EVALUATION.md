# How forecasts are scored and reported

_Phase 2 (D-012). Code: `soren/models/`, `soren/evaluation/`, `soren/reports/evaluation.py`._

## The three models (v0.1.0)

| Model | What it does | Abstains when |
|---|---|---|
| `league-frequency` | Same probabilities for every match: home/draw/away rates of the last 3 years. The baseline every other model must beat. | no training matches |
| `elo` | Soren's own Elo ratings rebuilt from results (K=20, home advantage 60, goal-difference multiplier, 20% regression to 1500 between seasons, promoted teams start at the mean of the 3 lowest ratings). Rating gap → home/draw/away through an ordered-logit fitted on training matches only. | fewer than 200 matches to fit the rating→probability map |
| `dixon-coles` | Goal model from penaltyblog (MIT) on the last 3 years with time-decay weights (ξ = 0.0018/day, measured from the training cutoff). Also gives expected goals, over/under 2.5, both teams to score and the most likely scores. | fewer than 200 training matches, or a team with fewer than 6 matches in the window (e.g. a newly promoted club) |

Parameters are fixed by hand in v0.1.0 and were **not** tuned on the held-out seasons.
Each model's id includes a hash of its parameters (e.g. `elo@0.1.0+b3d559e6`), so any
change creates a new model version and old forecasts stay attributed to the old one.
The LLM never produces or changes these probabilities.

## Walk-forward backtest (no look-ahead)

1. Held-out seasons default to 2014-15 → current; earlier seasons are training only.
2. Time is cut into weekly blocks, Tuesday 00:00 UTC to the next Tuesday.
3. For each block the cutoff is one second before it starts. Every model is refitted from
   scratch on matches whose result was known by then (kickoff + 3 hours; or the next day
   if the kickoff time is unknown).
4. Every finished match kicking off inside the block is forecast. Nothing is updated
   inside a block.
5. `result_unavailable`, postponed and scheduled fixtures are never used as results.

Tests prove: changing future results does not change any earlier forecast, every
cutoff is before kickoff, reruns give identical numbers, and every forecast is a valid
probability distribution. The ledger independently rejects a backtest forecast whose
cutoff is not before kickoff.

## Scores (lower is better)

- **RPS** (ranked probability score, 0–1): main score; it knows a draw is "between" a
  home and an away win.
- **Brier** (0–2) and **log loss** (nats).
- **Calibration**: reliability table (forecast bins vs observed frequency) and ECE.
- **Goal markets**: Brier score for over 2.5 goals and both teams to score.
- **Better than the baseline?** Mean per-match RPS difference against
  `league-frequency` with a 95% paired bootstrap interval (fixed seed). "Better" only
  if the whole interval is below 0.

Models are compared on the **common set** (matches every model forecast), so a model
cannot look better by abstaining on hard matches. Coverage and abstention reasons are
reported for each model. The run fails if the common set has fewer than 300 matches.

## Running it

- GitHub → Actions → **backtest** → Run workflow. The report prints in the log and is
  attached as the `evaluation-report` artifact. With "store" ticked, every backtest
  forecast is saved in the ledger as `kind = 'backtest'` (rerunning adds nothing new).
- Locally: `soren backtest run --competition en.1 [--from 2014-15] [--to 2025-26] [--store]`.

The latest report is `reports/evaluation_en.1.md`; its numbers are only valid with the
generation date printed at its top.

## Live forecasts and scoring (Phase 3, D-014)

The `sync-current` workflow runs twice a day (07:17 and 22:47 UTC). Each run:
1. downloads this season's fixtures and results from FPL;
2. **resolves** finished matches that have live forecasts, records which providers
   reported the score, and **scores** the last forecast revision of each model with the
   same RPS, Brier and log loss as the backtest;
3. **forecasts** every match in the next 7 days with the three backtested models (the
   same model versions);
4. writes `reports/live_en.1.md`, with upcoming chances and the scorecard so far.

Ledger rules:
- The database stamps every live forecast and rejects any made at or after kickoff.
- A new revision is stored only when the inputs change: new results, a moved kickoff or
  a different abstention.
- Abstentions are stored too, so coverage is honest.

Soren abstains when the data is stale: the last FPL download is over 36 hours old, or a
match that kicked off over 6 hours ago still has no result. Postponed matches are not
scored until they are played. A corrected score adds a new resolution, never an edit.
Results confirmed by one source only are labelled as such (D-009).

## Soren vs the bookmaker market (D-016, approved 2026-12-13)

- **Source:** football-data.co.uk season files, which carry bookmaker odds next to the
  results. `soren ingest odds` stores, per finished match, whichever of these the file
  has: Pinnacle closing, market-average closing, Pinnacle before the round, and
  market average before the round (older files: `BbAv*`). Each past season is
  downloaded once; the current season is refreshed on every run.
- **Margin removed** with Shin's method (penaltyblog), stored next to the raw odds in
  `soren.market_odds`, which is append-only. A row is stored only if the file's score
  matches Soren's stored result. An unknown team name skips that season and is
  reported, never guessed.
- **Never a model input.** Odds only feed this comparison and, later, paper positions
  (D-021).
- **Report:** `soren report market` → `reports/market_en.1.md`. For each price source,
  on the same matches:
  - log loss, RPS, Brier and calibration for the market and each model;
  - "model minus market" with a paired bootstrap interval;
  - a season-by-season table.
- **Value check:** one rule, fixed in advance. Back the outcome where the model's
  expected value at Pinnacle's pre-round price is above 5%. The check measures
  closing-line value against Pinnacle's closing price, and flat-stake return. It is
  retrospective and indicative; the bar for a real edge is in D-021.
- **Run it:** the `market-compare` workflow (manual).

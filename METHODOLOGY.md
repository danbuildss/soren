# Soren — Methodology

This document describes what Soren actually does. Sections marked _planned_ are not built.

## 1. Historical data (built)

- **Source:** OpenFootball `football.json`, licence **CC0 1.0** (public domain; verified
  2026-12-12 from the repository's LICENSE.md). English Premier League (`en.1`) from
  2010-11. Current coverage is in `reports/dataset_coverage_en.1.md`, generated from the
  database by `soren report coverage`.
- **Validation:** every match is validated (teams resolve to canonical ids; integer scores
  0–30; half-time ≤ full-time; one home/away pairing per season; a full season is a double
  round-robin). Rejected/repaired/flagged records are logged with original values.
- **Known source defects** are listed in `docs/data-audit.md`.
- **Kickoff times** are published in UK local time and converted to UTC with
  `Europe/London` daylight-saving rules.
- **Status:** score present → `finished`; no score and kickoff in the future → `scheduled`;
  no score and kickoff passed → `result_unavailable` (excluded from training and never
  treated as a result).

## 2. Statistical models (_planned — Phase 2_)

1. League-frequency baseline: historical home/draw/away rates from the training window.
2. Elo baseline: Soren's own Elo history; draw probability fitted on training data.
3. Dixon-Coles goal model via `penaltyblog` (MIT licence, v1.13.2 verified installable on
   Python 3.12) with time-decay weights.

Outputs: P(home/draw/away), goal totals, BTTS, scoreline grid; validated (finite, in
[0,1], sums to 1 within 1e-9 before storage at 1e-6).

## 3. Walk-forward backtesting (_planned — Phase 2_)

For each held-out matchday, models are refit using only matches with kickoff strictly
before the matchday's first kickoff. The ledger rejects any backtest forecast whose
training cutoff is not before kickoff. Model version, training cutoff, data snapshot ids
and feature availability are stored with every forecast.

## 4. Evaluation (_planned — Phase 2/5_)

Multiclass Brier score, log loss, ranked probability score, calibration (reliability
bins), coverage and abstention rate — always against the league-frequency baseline, over
all eligible forecasts including bad ones. No claim of superiority without sufficient
out-of-sample evidence.

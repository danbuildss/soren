"""Model 1 — league-frequency baseline.

Predicts the same probabilities for every match: the home/draw/away rates (and goal
totals / both-teams-to-score rates) observed in the training window. Any useful model
must beat this.
"""

from __future__ import annotations

import pandas as pd

from soren.models.base import Forecast, Model, window


class LeagueFrequency(Model):
    family = "league-frequency"
    version = "0.1.0"

    def __init__(self, window_days: int = 3 * 365):
        self.window_days = window_days
        self._probs: tuple[float, float, float] | None = None
        self._markets: dict = {}

    def params(self) -> dict:
        return {"window_days": self.window_days}

    def fit(self, train: pd.DataFrame, cutoff: pd.Timestamp) -> None:
        w = window(train, cutoff, self.window_days)
        if len(w) == 0:
            self._probs = None
            return
        n = len(w)
        h = int((w.hg > w.ag).sum())
        d = int((w.hg == w.ag).sum())
        self._probs = (h / n, d / n, (n - h - d) / n)
        total = w.hg + w.ag
        self._markets = {
            "over_2_5": float((total > 2.5).mean()),
            "btts": float(((w.hg > 0) & (w.ag > 0)).mean()),
            "n_training": n,
        }

    def predict(self, fixtures: pd.DataFrame) -> list[Forecast]:
        if self._probs is None:
            return [Forecast(int(f), None, abstain_reason="no training data")
                    for f in fixtures.fixture_id]
        return [Forecast(int(f), self._probs, dict(self._markets)) for f in fixtures.fixture_id]

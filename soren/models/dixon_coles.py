"""Model 3 — Dixon-Coles goal model (penaltyblog implementation, MIT licence).

Fitted on the last `window_days` of training matches with exponential time-decay
weights (xi per day). Abstains for a team with fewer than `min_team_matches` matches in
the window (e.g. a newly promoted team early in the season) instead of guessing.
Outputs 1X2, expected goals, over/under 2.5, both teams to score and top scorelines.
"""

from __future__ import annotations

import pandas as pd
import penaltyblog as pb

from soren.models.base import Forecast, Model, window


class DixonColes(Model):
    family = "dixon-coles"
    version = "0.1.0"

    def __init__(self, window_days: int = 3 * 365, xi: float = 0.0018,
                 min_team_matches: int = 6, max_goals: int = 15):
        self.window_days, self.xi = window_days, xi
        self.min_team_matches, self.max_goals = min_team_matches, max_goals
        self._model = None
        self._counts: dict[str, int] = {}

    def params(self) -> dict:
        return {"window_days": self.window_days, "xi": self.xi,
                "min_team_matches": self.min_team_matches, "max_goals": self.max_goals,
                "penaltyblog": pb.__version__}

    def fit(self, train: pd.DataFrame, cutoff: pd.Timestamp) -> None:
        w = window(train, cutoff, self.window_days)
        self._counts = pd.concat([w.home, w.away]).value_counts().to_dict()
        if len(w) < 200:
            self._model = None
            return
        # weights relative to the cutoff (not "today"): reproducible and leak-free
        dates = w.kickoff_utc.dt.tz_convert("UTC").dt.tz_localize(None)
        weights = pb.models.dixon_coles_weights(
            dates, self.xi, base_date=cutoff.tz_convert("UTC").tz_localize(None))
        m = pb.models.DixonColesGoalModel(
            w.hg.astype(int).values, w.ag.astype(int).values, w.home.values, w.away.values,
            weights=weights)
        m.fit()
        self._model = m

    def predict(self, fixtures: pd.DataFrame) -> list[Forecast]:
        out = []
        for row in fixtures.itertuples(index=False):
            if self._model is None:
                out.append(Forecast(int(row.fixture_id), None,
                                    abstain_reason="not enough training matches"))
                continue
            short = [t for t in (row.home, row.away)
                     if self._counts.get(t, 0) < self.min_team_matches]
            if short:
                out.append(Forecast(int(row.fixture_id), None, abstain_reason=(
                    f"fewer than {self.min_team_matches} recent matches for {', '.join(short)}")))
                continue
            g = self._model.predict(row.home, row.away, max_goals=self.max_goals)
            grid = g.grid
            top = sorted(((float(grid[i][j]), i, j) for i in range(min(7, len(grid)))
                          for j in range(min(7, len(grid[0])))), reverse=True)[:5]
            out.append(Forecast(
                int(row.fixture_id), (float(g.home_win), float(g.draw), float(g.away_win)),
                {"exp_goals": [round(float(g.home_goal_expectation), 3),
                               round(float(g.away_goal_expectation), 3)],
                 "over_2_5": round(float(g.total_goals("over", 2.5)), 4),
                 "btts": round(float(g.btts_yes), 4),
                 "scorelines": [{"score": f"{i}-{j}", "p": round(p, 4)} for p, i, j in top]}))
        return out

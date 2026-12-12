"""Model 2 — Elo baseline (Soren's own ratings; no external ratings are used).

Ratings are rebuilt from scratch at every cutoff from training matches only:
  * start 1500; K=20; home advantage 60 Elo points;
  * goal-difference multiplier (1, 1.5, (11+gd)/8) as in the World Football Elo system;
  * between seasons, ratings regress 20% toward 1500;
  * a team new to the league starts at the mean of the three lowest ratings at the end
    of the previous season (a promoted team is usually weak relative to the league).
Rating difference -> home/draw/away through an ordered-logit fitted on training matches
(pre-match rating differences), excluding the first `burn_in_seasons` of ratings.
Parameters are fixed in v0.1 (not tuned on held-out data).
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit

from soren.models.base import Forecast, Model


class Elo(Model):
    family = "elo"
    version = "0.1.0"

    def __init__(self, k: float = 20.0, home_adv: float = 60.0, regress: float = 0.2,
                 burn_in_seasons: int = 2, mapping_seasons: int = 4,
                 min_mapping_matches: int = 200):
        self.k, self.home_adv, self.regress = k, home_adv, regress
        self.burn_in_seasons, self.mapping_seasons = burn_in_seasons, mapping_seasons
        self.min_mapping_matches = min_mapping_matches
        self.ratings: dict[str, float] = {}
        self._theta: np.ndarray | None = None
        self._season: str | None = None
        self._prev_season_teams: set[str] = set()
        self._season_teams: set[str] = set()

    def params(self) -> dict:
        return {"k": self.k, "home_adv": self.home_adv, "regress": self.regress,
                "burn_in_seasons": self.burn_in_seasons, "mapping_seasons": self.mapping_seasons,
                "min_mapping_matches": self.min_mapping_matches}

    # -- ratings
    def _new_season(self, season: str) -> None:
        if self._season is not None:
            for t in self.ratings:
                self.ratings[t] = 1500 + (1 - self.regress) * (self.ratings[t] - 1500)
            self._prev_season_teams = self._season_teams
        self._season, self._season_teams = season, set()

    def _rating(self, team: str) -> float:
        if team not in self.ratings:
            prev = sorted(self.ratings[t] for t in self._prev_season_teams if t in self.ratings)
            self.ratings[team] = float(np.mean(prev[:3])) if len(prev) >= 3 else 1500.0
        self._season_teams.add(team)
        return self.ratings[team]

    @staticmethod
    def _gd_mult(gd: int) -> float:
        gd = abs(gd)
        return 1.0 if gd <= 1 else 1.5 if gd == 2 else (11 + gd) / 8

    def fit(self, train: pd.DataFrame, cutoff: pd.Timestamp) -> None:
        self.ratings, self._season = {}, None
        self._prev_season_teams, self._season_teams = set(), set()
        diffs, outcomes, seasons = [], [], []
        for row in train.sort_values(["kickoff_utc", "fixture_id"]).itertuples(index=False):
            if row.season != self._season:
                self._new_season(row.season)
            rh, ra = self._rating(row.home), self._rating(row.away)
            dr = rh - ra + self.home_adv
            diffs.append(dr)
            outcomes.append(0 if row.hg > row.ag else 1 if row.hg == row.ag else 2)
            seasons.append(row.season)
            expected = 1 / (1 + 10 ** (-dr / 400))
            score = 1.0 if row.hg > row.ag else 0.5 if row.hg == row.ag else 0.0
            delta = self.k * self._gd_mult(row.hg - row.ag) * (score - expected)
            self.ratings[row.home] = rh + delta
            self.ratings[row.away] = ra - delta
        order = sorted(set(seasons))
        usable = set(order[self.burn_in_seasons:][-self.mapping_seasons:])
        idx = [i for i, s in enumerate(seasons) if s in usable]
        self._theta = _fit_ordered_logit(np.array(diffs)[idx], np.array(outcomes)[idx]) \
            if len(idx) >= self.min_mapping_matches else None

    def predict(self, fixtures: pd.DataFrame) -> list[Forecast]:
        out = []
        for row in fixtures.itertuples(index=False):
            if self._theta is None:
                out.append(Forecast(int(row.fixture_id), None,
                                    abstain_reason="not enough rated history to map ratings"))
                continue
            if row.season != self._season:
                self._new_season(row.season)  # season boundary between training and forecast
            dr = self._rating(row.home) - self._rating(row.away) + self.home_adv
            out.append(Forecast(int(row.fixture_id), _ordered_probs(self._theta, dr),
                                {"rating_home": round(self.ratings[row.home], 1),
                                 "rating_away": round(self.ratings[row.away], 1)}))
        return out


def _ordered_probs(theta: np.ndarray, dr: float) -> tuple[float, float, float]:
    b, c1, gap = theta
    c2 = c1 + math.exp(gap)  # c2 > c1 always
    # latent "away-ness" decreases with dr: P(away)=σ(c1 - b·dr), P(away or draw)=σ(c2 - b·dr)
    p_away = float(expit(c1 - b * dr))
    p_away_draw = float(expit(c2 - b * dr))
    return (1 - p_away_draw, p_away_draw - p_away, p_away)


def _fit_ordered_logit(dr: np.ndarray, y: np.ndarray) -> np.ndarray:
    def nll(theta):
        b, c1, gap = theta
        c2 = c1 + np.exp(gap)
        pa = expit(c1 - b * dr)
        pad = expit(c2 - b * dr)
        p = np.where(y == 2, pa, np.where(y == 1, pad - pa, 1 - pad))
        return -np.sum(np.log(np.clip(p, 1e-12, 1)))

    res = minimize(nll, x0=np.array([0.005, -1.0, 0.0]), method="Nelder-Mead",
                   options={"xatol": 1e-8, "fatol": 1e-8, "maxiter": 5000})
    return res.x

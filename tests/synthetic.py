"""Deterministic synthetic league for model tests (no real data involved)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from soren.evaluation.data import prepare


def league(n_teams: int = 10, seasons: int = 6, seed: int = 7,
           first_year: int = 2015) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    teams = [f"team-{chr(97 + i)}" for i in range(n_teams)]
    attack = rng.normal(0, 0.3, n_teams)
    defence = rng.normal(0, 0.3, n_teams)
    rows, fid = [], 1
    for s in range(seasons):
        year = first_year + s
        label = f"{year}-{(year + 1) % 100:02d}"
        day = pd.Timestamp(f"{year}-08-01 15:00", tz="UTC")
        day += pd.Timedelta(days=(5 - day.weekday()) % 7)  # first Saturday
        # circle-method double round robin
        order = list(range(n_teams))
        rounds = []
        for _ in range(n_teams - 1):
            rounds.append([(order[i], order[-1 - i]) for i in range(n_teams // 2)])
            order = [order[0], order[-1], *order[1:-1]]
        rounds += [[(a, h) for h, a in r] for r in rounds]
        for r in rounds:
            for h, a in r:
                lh = np.exp(0.25 + attack[h] - defence[a])
                la = np.exp(attack[a] - defence[h])
                rows.append({"fixture_id": fid, "season": label, "kickoff_utc": day,
                             "kickoff_date": day.date(), "home": teams[h], "away": teams[a],
                             "hg": int(rng.poisson(lh)), "ag": int(rng.poisson(la)),
                             "result_snapshot_id": None})
                fid += 1
            day += pd.Timedelta(days=7)
    return prepare(pd.DataFrame(rows))

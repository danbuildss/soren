"""Walk-forward backtest with strict temporal separation.

Time is cut into weekly blocks (Tuesday 00:00 UTC to the next Tuesday). For each block:
  * cutoff = one second before the block starts;
  * every model is refitted from scratch on matches whose result was known by the cutoff
    (see soren.evaluation.data.RESULT_KNOWN_AFTER);
  * every match kicking off inside the block is forecast, with no in-block updating.
So a forecast never sees its own result or any later one. Models may abstain; abstentions
are counted, never filled in.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from soren.models.base import Forecast, Model

BLOCK = pd.Timedelta(days=7)


@dataclass
class BacktestResult:
    competition: str
    eval_seasons: list[str]
    models: list[Model]
    test: pd.DataFrame                                  # held-out matches with outcomes
    forecasts: dict[str, dict[int, Forecast]] = field(default_factory=dict)
    cutoffs: dict[int, pd.Timestamp] = field(default_factory=dict)  # fixture -> cutoff
    n_blocks: int = 0


def block_start(ts: pd.Timestamp) -> pd.Timestamp:
    """The Tuesday 00:00 UTC on or before ts."""
    day = ts.tz_convert("UTC").normalize()
    return day - pd.Timedelta(days=(day.weekday() - 1) % 7)


def run_backtest(df: pd.DataFrame, models: Sequence[Model], eval_seasons: Sequence[str],
                 competition: str = "", progress: Callable[[str], None] | None = None,
                 ) -> BacktestResult:
    test_all = df[df.season.isin(eval_seasons)]
    res = BacktestResult(competition, list(eval_seasons), list(models), test_all.copy(),
                         {m.version_id: {} for m in models})
    if test_all.empty:
        return res
    starts = sorted({block_start(t) for t in test_all.kickoff_utc})
    for i, start in enumerate(starts):
        cutoff = start - pd.Timedelta(seconds=1)
        block = test_all[(test_all.kickoff_utc >= start) & (test_all.kickoff_utc < start + BLOCK)]
        train = df[df.known_after <= cutoff]
        assert (train.kickoff_utc < start).all()  # strict temporal separation
        for m in models:
            m.fit(train, cutoff)
            for f in m.predict(block):
                res.forecasts[m.version_id][f.fixture_id] = f
        for fid in block.fixture_id:
            res.cutoffs[int(fid)] = cutoff
        res.n_blocks += 1
        if progress and (i % 20 == 0 or i == len(starts) - 1):
            progress(f"block {i + 1}/{len(starts)} ({start:%Y-%m-%d}): "
                     f"{len(train)} training matches, {len(block)} forecast")
    return res


def arrays(res: BacktestResult, version_id: str, fixture_ids) -> tuple[np.ndarray, np.ndarray]:
    fc = res.forecasts[version_id]
    p = np.array([fc[f].probs for f in fixture_ids], dtype=float).reshape(-1, 3)
    y = res.test.set_index("fixture_id").loc[list(fixture_ids), "outcome"].to_numpy()
    return p, y


def covered(res: BacktestResult, version_id: str) -> list[int]:
    fc = res.forecasts[version_id]
    return [int(f) for f in res.test.fixture_id if fc.get(int(f)) and fc[int(f)].probs]


def common_subset(res: BacktestResult) -> list[int]:
    sets = [set(covered(res, m.version_id)) for m in res.models]
    keep = set.intersection(*sets) if sets else set()
    return [int(f) for f in res.test.fixture_id if int(f) in keep]


def paired_bootstrap(a: np.ndarray, b: np.ndarray, n: int = 2000, seed: int = 20261212,
                     ) -> tuple[float, float, float]:
    """Mean of (a - b) per-match score differences with a 95% bootstrap interval.

    Fixed seed so the report is reproducible.
    """
    d = np.asarray(a) - np.asarray(b)
    rng = np.random.default_rng(seed)
    means = d[rng.integers(0, len(d), size=(n, len(d)))].mean(axis=1)
    return float(d.mean()), float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))

"""Shared forecast types and probability validation.

Every model takes a training table that contains ONLY matches that kicked off strictly
before the forecast's cutoff, and returns a Forecast per fixture (or an abstention).
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field

import pandas as pd

OUTCOMES = ("home", "draw", "away")
TOL = 1e-9

# Training/eval table columns (see soren.evaluation.data.load_finished)
COLUMNS = ("fixture_id", "season", "kickoff_utc", "home", "away", "hg", "ag",
           "result_snapshot_id")


class ProbabilityError(ValueError):
    pass


def validate_probs(p: tuple[float, float, float]) -> tuple[float, float, float]:
    """Check a 1X2 distribution and remove floating-point drift.

    Raises if any value is not finite, negative, or the sum is off by more than 1e-6
    (a real modelling bug, not rounding). Returns values renormalised to sum to 1.
    """
    if len(p) != 3:
        raise ProbabilityError(f"expected 3 probabilities, got {len(p)}")
    if any(not math.isfinite(x) for x in p):
        raise ProbabilityError(f"non-finite probability in {p}")
    if any(x < -TOL for x in p):
        raise ProbabilityError(f"negative probability in {p}")
    s = sum(p)
    if abs(s - 1) > 1e-6:
        raise ProbabilityError(f"probabilities sum to {s}, not 1")
    q = tuple(max(0.0, x) / s for x in p)
    return q  # type: ignore[return-value]


@dataclass(frozen=True)
class Forecast:
    fixture_id: int
    probs: tuple[float, float, float] | None
    markets: dict = field(default_factory=dict)
    abstain_reason: str | None = None

    def __post_init__(self):
        if (self.probs is None) == (self.abstain_reason is None):
            raise ValueError("a forecast has probabilities xor an abstention reason")
        if self.probs is not None:
            object.__setattr__(self, "probs", validate_probs(self.probs))


class Model:
    family: str = ""
    version: str = ""

    def params(self) -> dict:
        raise NotImplementedError

    @property
    def version_id(self) -> str:
        digest = hashlib.sha256(json.dumps(self.params(), sort_keys=True).encode()).hexdigest()
        return f"{self.family}@{self.version}+{digest[:8]}"

    def fit(self, train: pd.DataFrame, cutoff: pd.Timestamp) -> None:
        raise NotImplementedError

    def predict(self, fixtures: pd.DataFrame) -> list[Forecast]:
        raise NotImplementedError


def window(train: pd.DataFrame, cutoff: pd.Timestamp, days: int) -> pd.DataFrame:
    return train[train["kickoff_utc"] >= cutoff - pd.Timedelta(days=days)]

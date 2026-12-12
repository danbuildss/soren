"""Proper scoring rules for 1X2 forecasts. Outcomes are indexed 0=home, 1=draw, 2=away.

All functions take an (n, 3) probability array and an (n,) integer outcome array and
return the mean score (lower is better for every metric here).
"""

from __future__ import annotations

import numpy as np

EPS = 1e-15


def _check(p: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    p = np.asarray(p, dtype=float)
    y = np.asarray(y, dtype=int)
    if p.ndim != 2 or p.shape[1] != 3 or len(p) != len(y):
        raise ValueError("expected p of shape (n, 3) and y of shape (n,)")
    if len(y) == 0:
        raise ValueError("no forecasts to score")
    if not np.allclose(p.sum(axis=1), 1, atol=1e-6) or (p < 0).any():
        raise ValueError("rows of p must be probability distributions")
    if not np.isin(y, (0, 1, 2)).all():
        raise ValueError("outcomes must be 0, 1 or 2")
    return p, y


def onehot(y: np.ndarray) -> np.ndarray:
    return np.eye(3)[np.asarray(y, dtype=int)]


def brier_each(p, y) -> np.ndarray:
    """Multi-class Brier score per match: summed squared error over 3 outcomes (0..2)."""
    p, y = _check(p, y)
    return np.sum((p - onehot(y)) ** 2, axis=1)


def log_loss_each(p, y) -> np.ndarray:
    """Negative natural log of the probability given to what happened, per match."""
    p, y = _check(p, y)
    return -np.log(np.clip(p[np.arange(len(y)), y], EPS, 1))


def rps_each(p, y) -> np.ndarray:
    """Ranked probability score per match (order home < draw < away), 0..1."""
    p, y = _check(p, y)
    cp = np.cumsum(p, axis=1)[:, :2]
    co = np.cumsum(onehot(y), axis=1)[:, :2]
    return np.sum((cp - co) ** 2, axis=1) / 2


def brier(p, y) -> float:
    return float(brier_each(p, y).mean())


def log_loss(p, y) -> float:
    return float(log_loss_each(p, y).mean())


def rps(p, y) -> float:
    return float(rps_each(p, y).mean())


def calibration_table(p, y, bins: int = 10) -> list[dict]:
    """Reliability table pooling all three outcome probabilities.

    For each probability bin: number of forecasts, mean forecast probability and the
    observed frequency of the event.
    """
    p, y = _check(p, y)
    probs = p.ravel()
    hits = onehot(y).ravel()
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(probs, edges[1:-1]), 0, bins - 1)
    rows = []
    for b in range(bins):
        mask = idx == b
        if not mask.any():
            continue
        rows.append({"bin": f"{edges[b]:.1f}–{edges[b + 1]:.1f}", "n": int(mask.sum()),
                     "mean_forecast": float(probs[mask].mean()),
                     "observed": float(hits[mask].mean())})
    return rows


def ece(p, y, bins: int = 10) -> float:
    """Expected calibration error from the pooled reliability table."""
    rows = calibration_table(p, y, bins)
    n = sum(r["n"] for r in rows)
    return float(sum(r["n"] * abs(r["mean_forecast"] - r["observed"]) for r in rows) / n)


def binary_brier(p, hit) -> float:
    p = np.asarray(p, dtype=float)
    hit = np.asarray(hit, dtype=float)
    return float(np.mean((p - hit) ** 2))

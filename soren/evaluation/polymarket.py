"""Polymarket's past prices vs bookmakers vs results (D-024). Measurement only.

Uses the prices read back by `soren polymarket backfill`. For each fixed point before
Polymarket's listed start (24 h, 3 h, 1 h, last), a match counts only when all three
prices (home / draw / away) are stored; they are scaled to sum to 1. The bookmaker is
Pinnacle's closing price where football-data.co.uk has it, otherwise the market-average
closing price, margin removed. Lower log loss is better. Nothing here is a suggestion.
"""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd

from soren.evaluation.backtest import paired_bootstrap
from soren.evaluation.metrics import log_loss_each

POINTS = [("t24h", "24 hours before"), ("t3h", "3 hours before"), ("t1h", "1 hour before"),
          ("close", "last price before the start")]
BOOKMAKER = ["pinnacle_closing", "average_closing"]
OUT = ["home", "draw", "away"]


def load(conn, competition: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    hist = pd.DataFrame(conn.execute(
        """select h.fixture_id, s.label as season, h.point_name, m.outcome, h.price,
                  h.price_ts, h.game_start_utc, f.home_goals, f.away_goals,
                  th.name as home_name, ta.name as away_name
           from soren.polymarket_history h
           join soren.polymarket_markets m on m.id=h.market_ref
           join soren.fixtures f on f.id=h.fixture_id
           join soren.seasons s on s.id=f.season_id
           join soren.teams th on th.id=f.home_team_id
           join soren.teams ta on ta.id=f.away_team_id
           where f.competition_code=%s and f.status='finished'""",
        (competition,)).fetchall())
    bk = pd.DataFrame(conn.execute(
        """select m.fixture_id, m.source, m.p_home, m.p_draw, m.p_away
           from soren.market_odds m join soren.fixtures f on f.id=m.fixture_id
           where f.competition_code=%s and m.source = any(%s)""",
        (competition, BOOKMAKER)).fetchall())
    if not hist.empty:
        hist["price"] = hist["price"].astype(float)
        for c in ("price_ts", "game_start_utc"):
            hist[c] = pd.to_datetime(hist[c], utc=True)
    if not bk.empty:
        for c in ("p_home", "p_draw", "p_away"):
            bk[c] = bk[c].astype(float)
    return hist, bk


def matrix(hist: pd.DataFrame, point: str) -> pd.DataFrame:
    """One row per match with all three prices at `point`: raw, sum, scaled, age."""
    h = hist[(hist.point_name == point) & hist.price.notna()]
    if h.empty:
        return pd.DataFrame()
    wide = h.pivot_table(index="fixture_id", columns="outcome", values="price",
                         aggfunc="first")
    wide = wide.dropna(subset=[c for c in OUT if c in wide.columns])
    if not set(OUT) <= set(wide.columns) or wide.empty:
        return pd.DataFrame()
    wide = wide[OUT].copy()
    wide["raw_sum"] = wide[OUT].sum(axis=1)
    wide = wide[wide.raw_sum > 0]
    for c in OUT:
        wide[f"q_{c}"] = wide[c] / wide.raw_sum
    age = h.assign(age=(h.game_start_utc - h.price_ts).dt.total_seconds() / 60)
    wide["age_min"] = age.groupby("fixture_id").age.max().reindex(wide.index)
    info = hist.drop_duplicates("fixture_id").set_index("fixture_id")[
        ["season", "game_start_utc", "home_name", "away_name", "home_goals", "away_goals"]]
    return wide.join(info)


def bookmaker(bk: pd.DataFrame) -> pd.DataFrame:
    """Pinnacle closing where present, else the market-average closing price."""
    if bk.empty:
        return pd.DataFrame(columns=["source", "b_home", "b_draw", "b_away"])
    bk = bk.assign(rank=bk.source.map({s: i for i, s in enumerate(BOOKMAKER)}))
    best = bk.sort_values("rank").drop_duplicates("fixture_id").set_index("fixture_id")
    return best.rename(columns={"p_home": "b_home", "p_draw": "b_draw",
                                "p_away": "b_away"})[["source", "b_home", "b_draw", "b_away"]]


def _y(df: pd.DataFrame) -> np.ndarray:
    return np.where(df.home_goals > df.away_goals, 0,
                    np.where(df.home_goals == df.away_goals, 1, 2))


def compare(hist: pd.DataFrame, bk: pd.DataFrame) -> list[dict]:
    b = bookmaker(bk)
    rows = []
    for point, label in POINTS:
        w = matrix(hist, point)
        if w.empty:
            continue
        j = w.join(b, how="inner")
        row = {"point": point, "label": label, "matches": len(w), "paired": len(j),
               "raw_sum": float(w.raw_sum.mean()), "age_median": float(w.age_min.median()),
               "age_max": float(w.age_min.max())}
        if len(j) >= 10:
            y = _y(j)
            ll_pm = log_loss_each(j[[f"q_{c}" for c in OUT]].to_numpy(), y)
            ll_bk = log_loss_each(j[[f"b_{c}" for c in OUT]].to_numpy(), y)
            gap = (j[[f"q_{c}" for c in OUT]].to_numpy()
                   - j[[f"b_{c}" for c in OUT]].to_numpy())
            row.update(ll_pm=float(ll_pm.mean()), ll_bk=float(ll_bk.mean()),
                       diff=paired_bootstrap(ll_pm, ll_bk),
                       gap_mean=float(np.abs(gap).mean()),
                       gap_max=float(np.abs(gap).max()),
                       pinnacle=int((j.source == "pinnacle_closing").sum()))
        rows.append(row)
    return rows


def movement(hist: pd.DataFrame, bk: pd.DataFrame) -> dict | None:
    """Did Polymarket's price move towards the bookmaker close between 24 h and the start?"""
    a, z, b = matrix(hist, "t24h"), matrix(hist, "close"), bookmaker(bk)
    ids = sorted(set(a.index) & set(z.index) & set(b.index))
    if len(ids) < 10:
        return None
    qa = a.loc[ids, [f"q_{c}" for c in OUT]].to_numpy()
    qz = z.loc[ids, [f"q_{c}" for c in OUT]].to_numpy()
    bb = b.loc[ids, [f"b_{c}" for c in OUT]].to_numpy()
    d24 = np.abs(qa - bb).mean(axis=1)
    dz = np.abs(qz - bb).mean(axis=1)
    return {"matches": len(ids), "gap_24h": float(d24.mean()), "gap_close": float(dz.mean()),
            "towards": float((dz < d24).mean()), "away": float((dz > d24).mean())}


def largest_gaps(hist: pd.DataFrame, bk: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    j = matrix(hist, "close").join(bookmaker(bk), how="inner")
    if j.empty:
        return j
    gap = np.abs(j[[f"q_{c}" for c in OUT]].to_numpy() - j[[f"b_{c}" for c in OUT]].to_numpy())
    return j.assign(gap=gap.max(axis=1)).sort_values("gap", ascending=False).head(n)


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def render(hist: pd.DataFrame, bk: pd.DataFrame, competition: str,
           now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    L = [f"# Polymarket's past prices vs bookmakers ({competition})", "",
         f"As of {now:%Y-%m-%d %H:%M} UTC. D-024: measurement only, no suggestions. "
         "Polymarket's three prices are scaled to sum to 1; the bookmaker is Pinnacle's "
         "closing price where football-data.co.uk has it, otherwise the market-average "
         "closing price, margin removed. Lower log loss is better.", ""]
    if hist.empty:
        return "\n".join(L + ["No Polymarket past prices stored yet. Run "
                              "`soren polymarket backfill`."]) + "\n"
    n_fx = hist.fixture_id.nunique()
    seasons = sorted(hist.season.unique())
    missing = int(hist.price.isna().sum())
    L += [f"{n_fx} matches with Polymarket markets ({', '.join(seasons)}); "
          f"{len(hist)} prices asked for, {missing} with no usable point before the start.",
          "", "| When | Matches (all 3 prices) | With bookmaker | Polymarket total "
          "before scaling | Median age of price | Oldest | Polymarket log loss | "
          "Bookmaker log loss | Difference (95% interval) | Mean gap |",
          "|---|--:|--:|--:|--:|--:|--:|--:|---|--:|"]
    rows = compare(hist, bk)
    for r in rows:
        age = f"{r['age_median']:.0f} min | {r['age_max'] / 60:.1f} h"
        if "ll_pm" in r:
            m, lo, hi = r["diff"]
            L.append(f"| {r['label']} | {r['matches']} | {r['paired']} | "
                     f"{r['raw_sum']:.3f} | {age} | {r['ll_pm']:.4f} | {r['ll_bk']:.4f} | "
                     f"{m:+.4f} ({lo:+.4f} to {hi:+.4f}) | {r['gap_mean'] * 100:.1f} pts |")
        else:
            L.append(f"| {r['label']} | {r['matches']} | {r['paired']} | "
                     f"{r['raw_sum']:.3f} | {age} | – | – | too few to compare | – |")
    L += ["", "Difference = Polymarket minus bookmaker, per match. Above zero (whole "
          "interval): the bookmaker close was clearly more accurate; below zero: Polymarket "
          "was. Mean gap = average distance between the two, in percentage points per "
          "outcome. Age = how long before the start the price point was; last season's "
          "points are 3-hour averages, so they can be hours old."]
    if rows and "pinnacle" in rows[-1]:
        L += ["", f"Bookmaker source at the last point: {rows[-1]['pinnacle']} matches "
              f"Pinnacle, {rows[-1]['paired'] - rows[-1]['pinnacle']} market average."]
    mv = movement(hist, bk)
    if mv:
        L += ["", "## Did Polymarket move towards the bookmaker close?", "",
              f"{mv['matches']} matches with prices 24 h before and at the start. Average "
              f"gap to the bookmaker close: {mv['gap_24h'] * 100:.1f} pts at 24 h, "
              f"{mv['gap_close'] * 100:.1f} pts at the start. The gap narrowed in "
              f"{_pct(mv['towards'])} of matches and widened in {_pct(mv['away'])}."]
    g = largest_gaps(hist, bk)
    if not g.empty:
        L += ["", "## Largest gaps at the last price before the start", "",
              "| Date | Match | Polymarket H/D/A | Bookmaker H/D/A | Result |",
              "|---|---|---|---|---|"]
        for _, r in g.iterrows():
            L.append(f"| {r.game_start_utc:%Y-%m-%d} | {r.home_name} v {r.away_name} | "
                     f"{_pct(r.q_home)}/{_pct(r.q_draw)}/{_pct(r.q_away)} | "
                     f"{_pct(r.b_home)}/{_pct(r.b_draw)}/{_pct(r.b_away)} | "
                     f"{int(r.home_goals)}-{int(r.away_goals)} |")
    L += ["", "Past prices only: what was published, not what could have been traded at "
          "that size. No edge is claimed from this report (D-021 stage 1)."]
    return "\n".join(L) + "\n"

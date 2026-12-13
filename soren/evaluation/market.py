"""Soren vs the bookmaker market (D-016): the honest yardstick.

Compares Soren's stored backtest forecasts with bookmaker prices (margin removed) on
exactly the same finished matches. Lower scores are better. Differences are
"model minus market" with a paired 95% bootstrap interval: an interval entirely above
zero means the market was clearly better; entirely below zero, Soren was.

The "value check" is retrospective and indicative only. It uses one rule fixed in advance
(EDGE_RULE) and no other filter was tried. It answers: when Soren disagreed with the
price published before the round, did the closing price move towards Soren (closing-line
value, CLV), and what would flat 1-unit stakes have returned? Profit is noisy; CLV is the
better signal (D-021).
"""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd

from soren.evaluation.backtest import paired_bootstrap
from soren.evaluation.metrics import brier_each, ece, log_loss_each, rps_each
from soren.reports.live import FAMILY_LABEL, ORDER

EDGE_RULE = 0.05          # Soren's expected value at the pre-round price must exceed 5%
SOURCE_ORDER = ["pinnacle_closing", "average_closing", "pinnacle_pre", "average_pre"]
SOURCE_LABEL = {"pinnacle_closing": "Pinnacle closing", "average_closing":
                "market average closing", "pinnacle_pre": "Pinnacle before the round",
                "average_pre": "market average before the round"}


def load(conn, competition: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    fc = pd.DataFrame(conn.execute(
        """select f.id as fixture_id, s.label as season, f.kickoff_date, f.home_goals,
                  f.away_goals, mv.family, fc.p_home, fc.p_draw, fc.p_away
           from soren.fixtures f
           join soren.seasons s on s.id=f.season_id
           join lateral (select distinct on (model_version_id) * from soren.forecasts
                         where fixture_id=f.id and kind='backtest'
                         order by model_version_id, revision desc) fc on true
           join soren.model_versions mv on mv.id=fc.model_version_id
           where f.competition_code=%s and f.status='finished' and not fc.abstained""",
        (competition,)).fetchall())
    mk = pd.DataFrame(conn.execute(
        """select m.fixture_id, m.source, m.odds_home, m.odds_draw, m.odds_away, m.margin,
                  m.p_home, m.p_draw, m.p_away
           from soren.market_odds m join soren.fixtures f on f.id=m.fixture_id
           where f.competition_code=%s""", (competition,)).fetchall())
    for df in (fc, mk):
        for c in df.columns:
            if c.startswith(("p_", "odds_")) or c == "margin":
                df[c] = df[c].astype(float)
    return fc, mk


def _outcome(df: pd.DataFrame) -> np.ndarray:
    return np.where(df.home_goals > df.away_goals, 0,
                    np.where(df.home_goals == df.away_goals, 1, 2))


def _probs(df: pd.DataFrame) -> np.ndarray:
    return df[["p_home", "p_draw", "p_away"]].to_numpy()


def compare(fc: pd.DataFrame, mk: pd.DataFrame, source: str) -> dict | None:
    """Scores of the market and each model on the matches all of them cover."""
    m = mk[mk.source == source].set_index("fixture_id")
    fams = [f for f in ORDER if f in set(fc.family)]
    if m.empty or not fams:
        return None
    ids = set(m.index)
    for f in fams:
        ids &= set(fc[fc.family == f].fixture_id)
    ids = sorted(ids)
    if len(ids) < 30:
        return None
    base = fc[fc.family == fams[0]].set_index("fixture_id").loc[ids]
    y = _outcome(base)
    pm = _probs(m.loc[ids])
    out = {"source": source, "n": len(ids), "seasons": sorted(set(base.season)),
           "margin": float(m.loc[ids].margin.mean()), "rows": [], "diff": [],
           "by_season": []}
    scores = {"market": {"log_loss": log_loss_each(pm, y), "rps": rps_each(pm, y),
                         "brier": brier_each(pm, y), "ece": ece(pm, y)}}
    for f in fams:
        p = _probs(fc[fc.family == f].set_index("fixture_id").loc[ids])
        scores[f] = {"log_loss": log_loss_each(p, y), "rps": rps_each(p, y),
                     "brier": brier_each(p, y), "ece": ece(p, y), "p": p}
    for name in ["market", *fams]:
        s = scores[name]
        out["rows"].append({"name": name, "log_loss": float(s["log_loss"].mean()),
                            "rps": float(s["rps"].mean()), "brier": float(s["brier"].mean()),
                            "ece": s["ece"]})
    for f in fams:
        ll = paired_bootstrap(scores[f]["log_loss"], scores["market"]["log_loss"])
        rp = paired_bootstrap(scores[f]["rps"], scores["market"]["rps"])
        out["diff"].append({"name": f, "log_loss": ll, "rps": rp})
    seasons = base.season.to_numpy()
    best = min(fams, key=lambda f: scores[f]["log_loss"].mean())
    out["best"] = best
    for s in sorted(set(seasons)):
        k = seasons == s
        out["by_season"].append({"season": s, "n": int(k.sum()),
                                 "market": float(scores["market"]["log_loss"][k].mean()),
                                 "model": float(scores[best]["log_loss"][k].mean())})
    return out


def value_check(fc: pd.DataFrame, mk: pd.DataFrame, family: str) -> dict | None:
    """Retrospective test of one fixed rule: back the outcome whose expected value at
    the Pinnacle pre-round price exceeds EDGE_RULE; measure CLV against Pinnacle closing
    (margin removed) and flat-stake return at the pre-round price."""
    pre = mk[mk.source == "pinnacle_pre"].set_index("fixture_id")
    close = mk[mk.source == "pinnacle_closing"].set_index("fixture_id")
    model = fc[fc.family == family].set_index("fixture_id")
    ids = sorted(set(pre.index) & set(close.index) & set(model.index))
    if len(ids) < 30:
        return None
    pm = _probs(model.loc[ids])
    odds = pre.loc[ids][["odds_home", "odds_draw", "odds_away"]].to_numpy()
    pc = _probs(close.loc[ids])
    y = _outcome(model.loc[ids])
    ev = pm * odds - 1
    side = ev.argmax(axis=1)
    pick = ev.max(axis=1) > EDGE_RULE
    if pick.sum() < 10:
        return {"family": family, "matches": len(ids), "bets": int(pick.sum())}
    r = np.arange(len(ids))[pick]
    s = side[pick]
    clv = odds[r, s] * pc[r, s] - 1          # expected value at the closing price
    ret = np.where(y[r] == s, odds[r, s] - 1, -1.0)
    t = float(clv.mean() / (clv.std(ddof=1) / np.sqrt(len(clv))))
    lo, hi = np.quantile(np.random.default_rng(20261213).choice(
        ret, size=(2000, len(ret))).mean(axis=1), [0.025, 0.975])
    return {"family": family, "matches": len(ids), "bets": int(pick.sum()),
            "clv_mean": float(clv.mean()), "clv_t": t, "clv_positive": float((clv > 0).mean()),
            "roi": float(ret.mean()), "roi_ci": (float(lo), float(hi)),
            "by_outcome": {k: int((s == i).sum()) for i, k in enumerate(("home", "draw",
                                                                          "away"))}}


def _name(n: str) -> str:
    return "Market" if n == "market" else FAMILY_LABEL.get(n, n)


def render(fc: pd.DataFrame, mk: pd.DataFrame, competition: str,
           as_of: datetime | None = None) -> str:
    as_of = as_of or datetime.now(UTC)
    L = [f"# Soren vs the bookmaker market — {competition}", "",
         f"_Generated {as_of:%Y-%m-%d %H:%M} UTC from the stored backtest forecasts and "
         "football-data.co.uk odds (margin removed with Shin's method). Evaluation only "
         "(D-016): odds are never a model input. Lower scores are better._", ""]
    if mk.empty:
        return "\n".join(L + ["No market odds stored yet. Run `soren ingest odds`."]) + "\n"
    if fc.empty:
        return "\n".join(L + ["No backtest forecasts stored. Run the backtest with "
                              "`--store`."]) + "\n"
    any_result = False
    for source in SOURCE_ORDER:
        c = compare(fc, mk, source)
        if c is None:
            continue
        any_result = True
        L += [f"## Against {SOURCE_LABEL[source]}", "",
              f"{c['n']} matches, seasons {c['seasons'][0]} to {c['seasons'][-1]}. "
              f"Average bookmaker margin {c['margin'] * 100:.1f}%.", "",
              "| Forecaster | Log loss | RPS | Brier | Calibration error |",
              "|---|--:|--:|--:|--:|"]
        for r in c["rows"]:
            L.append(f"| {_name(r['name'])} | {r['log_loss']:.4f} | {r['rps']:.4f} | "
                     f"{r['brier']:.4f} | {r['ece']:.4f} |")
        L += ["", "Model minus market, per match (95% paired bootstrap interval). "
              "Above zero: the market was better.", "",
              "| Model | Log loss difference | RPS difference | Verdict |",
              "|---|---|---|---|"]
        for d in c["diff"]:
            m, lo, hi = d["log_loss"]
            verdict = ("market clearly better" if lo > 0 else "model clearly better"
                       if hi < 0 else "no clear difference")
            rm, rlo, rhi = d["rps"]
            L.append(f"| {_name(d['name'])} | {m:+.4f} ({lo:+.4f} to {hi:+.4f}) | "
                     f"{rm:+.4f} ({rlo:+.4f} to {rhi:+.4f}) | {verdict} |")
        L += ["", f"By season (log loss, market vs {_name(c['best'])}):", "",
              "| Season | Matches | Market | Model |", "|---|--:|--:|--:|"]
        L += [f"| {s['season']} | {s['n']} | {s['market']:.4f} | {s['model']:.4f} |"
              for s in c["by_season"]]
        L.append("")
    if not any_result:
        L.append("Not enough matches with both odds and backtest forecasts yet.")
    vals = [v for f in ORDER if (v := value_check(fc, mk, f)) and "clv_mean" in v]
    if vals:
        L += ["## Value check (retrospective, one fixed rule)", "",
              f"Rule fixed before looking: back the outcome where the model's expected value "
              f"at Pinnacle's pre-round price is above {EDGE_RULE:.0%}. No other rule was "
              "tried. CLV = expected value of that bet at Pinnacle's closing price (margin "
              "removed): above zero means the price moved towards the model.", "",
              "| Model | Matches | Bets | Mean CLV | CLV t-stat | Bets with CLV > 0 | "
              "Flat-stake return (95% interval) |", "|---|--:|--:|--:|--:|--:|---|"]
        for v in vals:
            lo, hi = v["roi_ci"]
            L.append(f"| {_name(v['family'])} | {v['matches']} | {v['bets']} | "
                     f"{v['clv_mean']:+.2%} | {v['clv_t']:.1f} | {v['clv_positive']:.0%} | "
                     f"{v['roi']:+.1%} ({lo:+.1%} to {hi:+.1%}) |")
        L += ["", "A real edge would show mean CLV above zero with a t-stat of 2.5 or more "
              "(D-021). This is past data with prices collected before the round, not "
              "the price you could actually get; treat it as a first look, not proof."]
    return "\n".join(L) + "\n"

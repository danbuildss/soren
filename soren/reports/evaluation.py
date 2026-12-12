"""Backtest evaluation report (Markdown). Every number is computed from the backtest."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np

from soren.evaluation import metrics as mt
from soren.evaluation.backtest import (
    BacktestResult,
    arrays,
    common_subset,
    covered,
    paired_bootstrap,
)

UNIFORM = "uniform (1/3 each — reference only)"


def _scores(p, y) -> dict:
    return {"brier": mt.brier(p, y), "log_loss": mt.log_loss(p, y), "rps": mt.rps(p, y),
            "ece": mt.ece(p, y)}


def summarise(res: BacktestResult) -> dict:
    """All report numbers as plain data (also printed as JSON by the CLI)."""
    common = common_subset(res)
    out: dict = {"competition": res.competition, "eval_seasons": res.eval_seasons,
                 "held_out_matches": len(res.test), "blocks": res.n_blocks,
                 "common_subset": len(common), "models": {}}
    for m in res.models:
        vid = m.version_id
        cov = covered(res, vid)
        reasons: dict[str, int] = {}
        for f in res.forecasts[vid].values():
            if f.abstain_reason:
                key = f.abstain_reason.split(" for ")[0]
                reasons[key] = reasons.get(key, 0) + 1
        entry = {"family": m.family, "params": m.params(), "forecast": len(cov),
                 "abstained": len(res.test) - len(cov),
                 "coverage": len(cov) / len(res.test) if len(res.test) else None,
                 "abstain_reasons": reasons}
        if common:
            p, y = arrays(res, vid, common)
            entry["common"] = _scores(p, y)
            entry["calibration"] = mt.calibration_table(p, y)
        if cov:
            entry["own"] = _scores(*arrays(res, vid, cov))
        out["models"][vid] = entry
    if common:
        y = res.test.set_index("fixture_id").loc[common, "outcome"].to_numpy()
        out["uniform"] = _scores(np.full((len(common), 3), 1 / 3), y)
        out["outcome_rates"] = {k: float((y == i).mean()) for i, k in
                                enumerate(("home", "draw", "away"))}
        out["by_season"] = _by_season(res, common)
        out["vs_baseline"] = _vs_baseline(res, common)
        out["markets"] = _markets(res, common)
    return out


def _by_season(res, common) -> dict:
    t = res.test.set_index("fixture_id").loc[common]
    rows = {}
    for season, ids in t.groupby("season").groups.items():
        ids = list(ids)
        rows[season] = {"n": len(ids), **{m.version_id: mt.rps(*arrays(res, m.version_id, ids))
                                          for m in res.models}}
    return rows


def _vs_baseline(res, common) -> dict:
    base = res.models[0].version_id
    pb, yb = arrays(res, base, common)
    base_rps = mt.rps_each(pb, yb)
    out = {}
    for m in res.models[1:]:
        p, y = arrays(res, m.version_id, common)
        mean, lo, hi = paired_bootstrap(mt.rps_each(p, y), base_rps)
        out[m.version_id] = {"baseline": base, "rps_diff": mean, "ci95": [lo, hi]}
    return out


def _markets(res, common) -> dict:
    t = res.test.set_index("fixture_id").loc[common]
    over = ((t.hg + t.ag) > 2.5).to_numpy()
    btts = ((t.hg > 0) & (t.ag > 0)).to_numpy()
    out = {"observed": {"over_2_5": float(over.mean()), "btts": float(btts.mean())}}
    for m in res.models:
        fc = res.forecasts[m.version_id]
        if not all("over_2_5" in fc[f].markets and "btts" in fc[f].markets for f in common):
            continue
        po = [fc[f].markets["over_2_5"] for f in common]
        pbt = [fc[f].markets["btts"] for f in common]
        out[m.version_id] = {"over_2_5_brier": mt.binary_brier(po, over),
                             "btts_brier": mt.binary_brier(pbt, btts)}
    return out


def render_markdown(s: dict, data_label: str, as_of: datetime | None = None) -> str:
    as_of = as_of or datetime.now(UTC)
    vids = list(s["models"])
    L = [f"# Backtest evaluation — {s['competition']}", "",
         f"_Generated {as_of:%Y-%m-%d %H:%M} UTC from {data_label}. "
         "All numbers are computed by `soren backtest run`; none are typed by hand._", "",
         "Lower is better for every score. Brier is 0–2, RPS is 0–1, log loss is in nats. "
         "ECE = expected calibration error (gap between forecast and observed frequency).", "",
         "## Set-up", "",
         f"- Held-out seasons: {', '.join(s['eval_seasons'])}",
         f"- Held-out finished matches: **{s['held_out_matches']}** in {s['blocks']} weekly "
         "blocks; each block is forecast by models refitted only on results known "
         "before the block started.",
         f"- Matches every model forecast (the fair comparison set): **{s['common_subset']}**",
         ""]
    L += ["## Coverage and abstention", "",
          "| Model | Forecast | Abstained | Coverage | Abstain reasons |", "|---|--:|--:|--:|---|"]
    for v in vids:
        e = s["models"][v]
        reasons = "; ".join(f"{k} ({n})" for k, n in e["abstain_reasons"].items()) or "—"
        cov = f"{e['coverage']:.1%}" if e["coverage"] is not None else "—"
        L.append(f"| `{v}` | {e['forecast']} | {e['abstained']} | {cov} | {reasons} |")
    if not s["common_subset"]:
        L += ["", "No match was forecast by every model; nothing to compare."]
        return "\n".join(L) + "\n"
    L += ["", f"## Scores on the common set ({s['common_subset']} matches)", "",
          "| Model | RPS | Brier | Log loss | ECE |", "|---|--:|--:|--:|--:|"]
    for v in vids:
        c = s["models"][v]["common"]
        L.append(f"| `{v}` | {c['rps']:.4f} | {c['brier']:.4f} | {c['log_loss']:.4f} | "
                 f"{c['ece']:.4f} |")
    u = s["uniform"]
    # pooled ECE is trivially ~0 for a constant 1/3 forecast, so it is not shown
    L.append(f"| {UNIFORM} | {u['rps']:.4f} | {u['brier']:.4f} | {u['log_loss']:.4f} | — |")
    r = s["outcome_rates"]
    L += ["", f"Observed outcomes on this set: home {r['home']:.1%}, draw {r['draw']:.1%}, "
          f"away {r['away']:.1%}.", "", "## Better than the baseline?", "",
          "Mean per-match RPS difference against the league-frequency baseline, with a 95% "
          "paired bootstrap interval. Negative = better than the baseline. If the interval "
          "crosses 0 the difference is not clear.", "",
          "| Model | RPS difference | 95% interval | Verdict |", "|---|--:|---|---|"]
    for v, d in s["vs_baseline"].items():
        lo, hi = d["ci95"]
        verdict = ("better" if hi < 0 else "worse" if lo > 0 else "not clearly different")
        L.append(f"| `{v}` | {d['rps_diff']:+.4f} | [{lo:+.4f}, {hi:+.4f}] | {verdict} |")
    L += ["", "## RPS by season (common set)", "",
          "| Season | Matches | " + " | ".join(f"`{v.split('+')[0]}`" for v in vids) + " |",
          "|---|--:|" + "--:|" * len(vids)]
    for season, row in s["by_season"].items():
        L.append(f"| {season} | {row['n']} | " + " | ".join(f"{row[v]:.4f}" for v in vids)
                 + " |")
    mk = s["markets"]
    L += ["", "## Goal markets (common set)", "",
          f"Observed: over 2.5 goals {mk['observed']['over_2_5']:.1%}, both teams scored "
          f"{mk['observed']['btts']:.1%}.", "",
          "| Model | Over 2.5 Brier | BTTS Brier |", "|---|--:|--:|"]
    for v in vids:
        if v in mk:
            L.append(f"| `{v}` | {mk[v]['over_2_5_brier']:.4f} | {mk[v]['btts_brier']:.4f} |")
    L += ["", "## Calibration (common set, all three outcomes pooled)", ""]
    for v in vids:
        L += [f"**`{v}`**", "", "| Forecast bin | n | Mean forecast | Observed |",
              "|---|--:|--:|--:|"]
        for row in s["models"][v]["calibration"]:
            L.append(f"| {row['bin']} | {row['n']} | {row['mean_forecast']:.3f} | "
                     f"{row['observed']:.3f} |")
        L.append("")
    L += ["## Model parameters", ""]
    for v in vids:
        L.append(f"- `{v}`: `{s['models'][v]['params']}`")
    return "\n".join(L) + "\n"

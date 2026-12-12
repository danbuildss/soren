"""Resolve finished matches that have live forecasts, and score those forecasts.

  * A resolution records the final score and which providers reported it
    (`verified_by`). Until a second free source exists (D-009) most will be FPL only,
    and reports say so.
  * If a provider later corrects a score, a new resolution supersedes the old one (the
    ledger is never edited) and forecasts are scored again against it.
  * Postponed matches are not resolved or scored. When replayed, they get new forecast
    revisions before the new kickoff and are scored then.
  * Only the last forecast revision per model (always made before kickoff) is scored.
    Abstentions are counted, never scored.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import numpy as np

from soren.evaluation import metrics as mt

OUTCOME_INDEX = {"home": 0, "draw": 1, "away": 2}


def _outcome(hg: int, ag: int) -> str:
    return "home" if hg > ag else "away" if hg < ag else "draw"


def resolve(conn, competition: str, log: Callable[[str], None] = print) -> dict:
    summary = {"resolved": 0, "corrected": 0, "scored": 0}
    with conn.transaction():
        rows = conn.execute(
            """select f.id, f.home_goals, f.away_goals, r.id as res_id,
                      r.home_goals as r_hg, r.away_goals as r_ag
               from soren.fixtures f
               left join soren.resolutions r on r.fixture_id = f.id and not exists (
                   select 1 from soren.resolutions r2 where r2.supersedes_id = r.id)
               where f.competition_code=%s and f.status='finished'
                 and exists (select 1 from soren.forecasts fc
                             where fc.fixture_id=f.id and fc.kind='live')
                 and (r.id is null or (r.home_goals, r.away_goals)
                                      is distinct from (f.home_goals, f.away_goals))""",
            (competition,)).fetchall()
        for r in rows:
            verified = conn.execute(
                """select distinct on (provider) provider, snapshot_id, home_goals, away_goals
                   from soren.fixture_observations where fixture_id=%s
                   order by provider, observed_at desc, id desc""", (r["id"],)).fetchall()
            agree = [{"provider": v["provider"], "snapshot_id": v["snapshot_id"]}
                     for v in verified
                     if (v["home_goals"], v["away_goals"]) == (r["home_goals"], r["away_goals"])]
            conn.execute(
                """insert into soren.resolutions
                   (fixture_id, outcome, home_goals, away_goals, verified_by, supersedes_id)
                   values (%s, %s, %s, %s, %s, %s)""",
                (r["id"], _outcome(r["home_goals"], r["away_goals"]), r["home_goals"],
                 r["away_goals"], json.dumps(agree), r["res_id"]))
            summary["corrected" if r["res_id"] else "resolved"] += 1

        todo = conn.execute(
            """select fc.id as forecast_id, r.id as resolution_id, r.outcome,
                      fc.p_home, fc.p_draw, fc.p_away
               from soren.resolutions r
               join lateral (
                   select distinct on (model_version_id) *
                   from soren.forecasts where fixture_id=r.fixture_id and kind='live'
                   order by model_version_id, revision desc) fc on true
               join soren.fixtures f on f.id = r.fixture_id
               where f.competition_code=%s and not fc.abstained
                 and r.outcome in ('home','draw','away')
                 and not exists (select 1 from soren.resolutions r2
                                 where r2.supersedes_id = r.id)
                 and not exists (select 1 from soren.evaluations e
                                 where e.forecast_id=fc.id and e.resolution_id=r.id)""",
            (competition,)).fetchall()
        if todo:
            p = np.array([[t["p_home"], t["p_draw"], t["p_away"]] for t in todo])
            y = np.array([OUTCOME_INDEX[t["outcome"]] for t in todo])
            b, ll, rp = mt.brier_each(p, y), mt.log_loss_each(p, y), mt.rps_each(p, y)
            with conn.cursor() as cur:
                cur.executemany(
                    """insert into soren.evaluations
                       (forecast_id, resolution_id, brier, log_loss, rps)
                       values (%s, %s, %s, %s, %s)""",
                    [(t["forecast_id"], t["resolution_id"], float(b[i]), float(ll[i]),
                      float(rp[i])) for i, t in enumerate(todo)])
        summary["scored"] = len(todo)
    log(f"resolutions: {summary['resolved']} new, {summary['corrected']} corrected; "
        f"{summary['scored']} forecasts scored")
    return summary

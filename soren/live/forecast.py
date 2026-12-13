"""Live forecasts (Phase 3, D-014): store every model's forecast before kickoff.

Rules
  * Forecast every scheduled fixture kicking off in the next `horizon` (default 7 days),
    with every model, refitted on all results stored before the cutoff.
  * The ledger stamps the time itself and rejects anything at or after kickoff.
  * A new revision is written only when the inputs change: the training results, the
    kickoff time, the model version or an abstention reason.
  * Stale data -> no new forecasts. Data is stale when the last FPL fixtures download is
    older than `max_sync_age`, or a match that kicked off more than `result_grace` ago
    still has no result. A fixture with no forecast yet then gets a stored abstention;
    an existing forecast is left standing (it was made before kickoff on fresh data).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

import pandas as pd

from soren.evaluation.data import load_finished
from soren.evaluation.ledger import FEATURES
from soren.models.base import Forecast, Model

MIN_LEAD = timedelta(minutes=5)       # do not race the kickoff
MAX_SYNC_AGE = timedelta(hours=36)
RESULT_GRACE = timedelta(hours=6)     # FPL marks matches finished after bonus points


def freshness(conn, competition: str, season: str, now: datetime,
              max_sync_age: timedelta = MAX_SYNC_AGE,
              result_grace: timedelta = RESULT_GRACE) -> list[str]:
    """Reasons the data is too stale to forecast on (empty list = fresh)."""
    reasons = []
    row = conn.execute(
        """select max(last_retrieved_at) as at from soren.source_snapshots
           where provider='fpl' and resource=%s""",
        (f"fixtures:{competition}:{season}",)).fetchone()
    if row["at"] is None:
        reasons.append("no current-season data downloaded yet")
    elif now - row["at"] > max_sync_age:
        reasons.append(f"current-season data last downloaded {row['at']:%Y-%m-%d %H:%M} UTC, "
                       f"more than {int(max_sync_age.total_seconds() // 3600)} hours ago")
    missing = conn.execute(
        """select f.home_team_id, f.away_team_id, f.kickoff_utc
           from soren.fixtures f join soren.seasons s on s.id=f.season_id
           where f.competition_code=%s and s.label=%s
             and f.status in ('scheduled','result_unavailable')
             and f.kickoff_utc < %s order by f.kickoff_utc""",
        (competition, season, now - result_grace)).fetchall()
    if missing:
        ex = ", ".join(f"{m['home_team_id']} v {m['away_team_id']} "
                       f"({m['kickoff_utc']:%d %b %H:%M} UTC)" for m in missing[:4])
        reasons.append(f"{len(missing)} played match(es) still have no result ({ex})")
    return reasons


def upcoming(conn, competition: str, now: datetime, horizon: timedelta) -> pd.DataFrame:
    rows = conn.execute(
        """select f.id as fixture_id, s.label as season, f.kickoff_utc,
                  f.home_team_id as home, f.away_team_id as away
           from soren.fixtures f join soren.seasons s on s.id=f.season_id
           where f.competition_code=%s and f.status='scheduled'
             and f.kickoff_utc > %s and f.kickoff_utc <= %s
           order by f.kickoff_utc, f.id""",
        (competition, now + MIN_LEAD, now + horizon)).fetchall()
    return pd.DataFrame(rows, columns=["fixture_id", "season", "kickoff_utc", "home", "away"])


def training_fingerprint(train: pd.DataFrame) -> str:
    h = hashlib.sha256()
    for r in train[["fixture_id", "hg", "ag"]].itertuples(index=False):
        h.update(f"{r.fixture_id}:{r.hg}:{r.ag};".encode())
    return h.hexdigest()


def _latest(conn, fixture_ids: list[int]) -> dict[tuple[int, str], dict]:
    if not fixture_ids:
        return {}
    rows = conn.execute(
        """select distinct on (fixture_id, model_version_id)
                  id, fixture_id, model_version_id, revision, data_snapshot_refs
           from soren.forecasts where kind='live' and fixture_id = any(%s)
           order by fixture_id, model_version_id, revision desc""",
        (fixture_ids,)).fetchall()
    return {(r["fixture_id"], r["model_version_id"]): r for r in rows}


def run_live_forecasts(conn, competition: str, season: str, models: Sequence[Model], *,
                       horizon: timedelta = timedelta(days=7),
                       log: Callable[[str], None] = print) -> dict:
    # Database transaction time: the ledger stamps generated_at with now() of the insert's
    # transaction, which is this same instant (one transaction) or later (autocommit), so
    # the stored cutoff can never be after generated_at.
    now = conn.execute("select now() as t").fetchone()["t"]
    fixtures = upcoming(conn, competition, now, horizon)
    summary = {"cutoff": now.isoformat(), "fixtures": len(fixtures), "written": 0,
               "unchanged": 0, "abstained": 0, "kept_while_stale": 0}
    stale = freshness(conn, competition, season, now)
    summary["stale_reasons"] = stale
    log(f"{len(fixtures)} fixtures kick off in the next {horizon.days} days")
    if fixtures.empty:
        return summary
    latest = _latest(conn, [int(f) for f in fixtures.fixture_id])

    if stale:
        log("data is stale: " + "; ".join(stale))
        reason = "data not fresh: " + "; ".join(stale)
        forecasts = {m.version_id: [Forecast(int(f), None, abstain_reason=reason)
                                    for f in fixtures.fixture_id] for m in models}
        refs = {"stale": True}
    else:
        df = load_finished(conn, competition)
        train = df[df.kickoff_utc < pd.Timestamp(now)]
        refs = {"training_sha256": training_fingerprint(train), "n_training": len(train),
                "last_result_kickoff": train.kickoff_utc.max().isoformat()
                if len(train) else None,
                "result_snapshots": sorted({int(x) for x in train.result_snapshot_id.dropna()
                                            })[-3:]}
        forecasts = {}
        for m in models:
            m.fit(train, pd.Timestamp(now))
            forecasts[m.version_id] = m.predict(fixtures)

    kickoffs = {int(r.fixture_id): r.kickoff_utc for r in fixtures.itertuples()}
    rows = []
    with conn.transaction():
        for m in models:
            conn.execute(
                """insert into soren.model_versions (id, family, version, params)
                   values (%s, %s, %s, %s) on conflict (id) do nothing""",
                (m.version_id, m.family, m.version, json.dumps(m.params())))
            for f in forecasts[m.version_id]:
                prev = latest.get((f.fixture_id, m.version_id))
                if stale and prev is not None:
                    summary["kept_while_stale"] += 1
                    continue
                my_refs = {**refs, "kickoff_utc": kickoffs[f.fixture_id].isoformat(),
                           "abstain_reason": f.abstain_reason}
                key = hashlib.sha256(json.dumps(my_refs, sort_keys=True).encode()).hexdigest()
                my_refs["input_sha256"] = key
                if prev is not None and prev["data_snapshot_refs"].get("input_sha256") == key:
                    summary["unchanged"] += 1
                    continue
                ph, pd_, pa = f.probs if f.probs else (None, None, None)
                rows.append((
                    f.fixture_id, m.version_id, prev["revision"] + 1 if prev else 1,
                    prev["id"] if prev else None, now, f.abstain_reason is not None,
                    f.abstain_reason, ph, pd_, pa, json.dumps(f.markets),
                    json.dumps(FEATURES), json.dumps(my_refs)))
                summary["abstained"] += f.probs is None
        with conn.cursor() as cur:
            cur.executemany(
                """insert into soren.forecasts
                   (fixture_id, model_version_id, kind, revision, supersedes_id,
                    training_cutoff, abstained, abstain_reason, p_home, p_draw, p_away,
                    markets, feature_availability, data_snapshot_refs)
                   values (%s, %s, 'live', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                rows)
    summary["written"] = len(rows)
    log(f"live forecasts: {summary['written']} written ({summary['abstained']} abstentions), "
        f"{summary['unchanged']} unchanged, {summary['kept_while_stale']} kept while stale")
    return summary

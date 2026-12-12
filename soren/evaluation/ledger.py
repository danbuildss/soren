"""Write backtest forecasts to the append-only ledger (kind='backtest').

Idempotent: a model version id contains a hash of its parameters, so re-running the
same backtest finds its rows already stored and inserts nothing (the ledger is never
updated). The database itself rejects any row whose training cutoff is not before kickoff.
"""

from __future__ import annotations

import json
import subprocess

from soren.evaluation.backtest import BacktestResult

# v0.1 models use only past match results; everything else is honestly marked absent.
FEATURES = {"results": True, "lineups": False, "injuries": False, "odds": False,
            "research": False}


def _code_sha() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True, timeout=5).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def store_backtest(conn, res: BacktestResult) -> dict[str, int]:
    sha = _code_sha()
    stored: dict[str, int] = {}
    with conn.transaction():
        for m in res.models:
            vid = m.version_id
            conn.execute(
                """insert into soren.model_versions (id, family, version, params, code_sha)
                   values (%s, %s, %s, %s, %s) on conflict (id) do nothing""",
                (vid, m.family, m.version, json.dumps(m.params()), sha))
            rows = []
            for fid, f in res.forecasts[vid].items():
                ph, pd_, pa = f.probs if f.probs else (None, None, None)
                rows.append((fid, vid, res.cutoffs[fid].to_pydatetime(),
                             f.abstain_reason is not None, f.abstain_reason, ph, pd_, pa,
                             json.dumps(f.markets),
                             json.dumps([]), json.dumps(FEATURES)))
            before = conn.execute("select count(*) as n from soren.forecasts "
                                  "where model_version_id = %s and kind = 'backtest'",
                                  (vid,)).fetchone()["n"]
            with conn.cursor() as cur:
                cur.executemany(
                    """insert into soren.forecasts
                       (fixture_id, model_version_id, kind, training_cutoff, abstained,
                        abstain_reason, p_home, p_draw, p_away, markets,
                        data_snapshot_refs, feature_availability)
                       values (%s, %s, 'backtest', %s, %s, %s, %s, %s, %s, %s, %s, %s)
                       on conflict (fixture_id, model_version_id, kind, revision) do nothing""",
                    rows)
            after = conn.execute("select count(*) as n from soren.forecasts "
                                 "where model_version_id = %s and kind = 'backtest'",
                                 (vid,)).fetchone()["n"]
            stored[vid] = after - before
    return stored

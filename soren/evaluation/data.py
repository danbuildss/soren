"""Load finished matches for modelling. Only `finished` fixtures with a score are used;
`result_unavailable`, postponed and scheduled fixtures are never treated as results."""

from __future__ import annotations

import pandas as pd

# A match's result counts as known 3 hours after kickoff; when no kickoff time is known,
# only from the next UTC day. Used to decide what is allowed in a training set.
RESULT_KNOWN_AFTER = pd.Timedelta(hours=3)


def load_finished(conn, competition: str) -> pd.DataFrame:
    rows = conn.execute(
        """select f.id as fixture_id, s.label as season, f.kickoff_utc, f.kickoff_date,
                  f.home_team_id as home, f.away_team_id as away,
                  f.home_goals as hg, f.away_goals as ag, f.result_snapshot_id
           from soren.fixtures f join soren.seasons s on s.id = f.season_id
           where f.competition_code = %s and f.status = 'finished'
           order by f.kickoff_date, f.kickoff_utc nulls last, f.id""",
        (competition,)).fetchall()
    return prepare(pd.DataFrame(rows, columns=[
        "fixture_id", "season", "kickoff_utc", "kickoff_date", "home", "away", "hg", "ag",
        "result_snapshot_id"]))


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    day = pd.to_datetime(df["kickoff_date"]).dt.tz_localize("UTC")
    ko = pd.to_datetime(df["kickoff_utc"], utc=True)
    df["kickoff_known"] = ko.notna()
    df["kickoff_utc"] = ko.fillna(day)                 # ordering only
    df["known_after"] = (ko + RESULT_KNOWN_AFTER).fillna(day + pd.Timedelta(days=1))
    df["hg"] = df["hg"].astype(int)
    df["ag"] = df["ag"].astype(int)
    df["outcome"] = (df.hg < df.ag).astype(int) * 2 + (df.hg == df.ag).astype(int)
    return df.sort_values(["kickoff_utc", "fixture_id"]).reset_index(drop=True)

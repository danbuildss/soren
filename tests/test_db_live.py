"""Phase 3: live forecasts, staleness rules, resolution and scoring, live report."""

import hashlib
from datetime import timedelta

import pytest

from soren.live.forecast import freshness, run_live_forecasts
from soren.live.resolve import resolve
from soren.models.dixon_coles import DixonColes
from soren.models.elo import Elo
from soren.models.frequency import LeagueFrequency
from soren.ops.health import run_health
from soren.reports.live import gather, render_markdown
from tests.synthetic import league

pytestmark = pytest.mark.db
SEASON = "2026-27"


def models():
    return [LeagueFrequency(), Elo(min_mapping_matches=100), DixonColes()]


class World:
    def __init__(self, c):
        self.c = c
        self.now = c.execute("select now() as t").fetchone()["t"]
        hist = league(n_teams=12, seasons=5, first_year=2021)
        self.teams = sorted(set(hist.home))
        c.execute("insert into soren.competitions values ('en.1','EPL','England','league',"
                  "'Europe/London',true)")
        self.sid = {}
        for label in [*hist.season.unique(), SEASON]:
            self.sid[label] = c.execute(
                "insert into soren.seasons (competition_code,label) values ('en.1',%s) "
                "returning id", (label,)).fetchone()["id"]
        for t in self.teams:
            c.execute("insert into soren.teams (id,name) values (%s,%s)", (t, t.title()))
        with c.cursor() as cur:
            cur.executemany(
                "insert into soren.fixtures (competition_code,season_id,home_team_id,"
                "away_team_id,kickoff_date,kickoff_utc,status,home_goals,away_goals) "
                "values ('en.1',%s,%s,%s,%s,%s,'finished',%s,%s)",
                [(self.sid[r.season], r.home, r.away, r.kickoff_utc.date(),
                  r.kickoff_utc.to_pydatetime(), r.hg, r.ag) for r in hist.itertuples()])
        self.snapshot = self.sync(self.now)

    def sync(self, at):
        body = f"fixtures {at}".encode()
        return self.c.execute(
            "insert into soren.source_snapshots (provider,resource,url,http_status,"
            "content_sha256,byte_size,payload,first_retrieved_at,last_retrieved_at) "
            "values ('fpl',%s,'https://example.invalid/fixtures/',200,%s,%s,'[]',%s,%s) "
            "returning id", (f"fixtures:en.1:{SEASON}", hashlib.sha256(body).hexdigest(),
                             len(body), at, at)).fetchone()["id"]

    def fixture(self, home, away, kickoff, status="scheduled", score=(None, None)):
        return self.c.execute(
            "insert into soren.fixtures (competition_code,season_id,home_team_id,away_team_id,"
            "kickoff_date,kickoff_utc,status,home_goals,away_goals) "
            "values ('en.1',%s,%s,%s,%s,%s,%s,%s,%s) returning id",
            (self.sid[SEASON], home, away, kickoff.date(), kickoff, status, *score)
        ).fetchone()["id"]

    def finish(self, fid, hg, ag, provider="fpl"):
        self.c.execute("update soren.fixtures set status='finished', home_goals=%s, "
                       "away_goals=%s where id=%s", (hg, ag, fid))
        self.c.execute(
            "insert into soren.fixture_observations (fixture_id,provider,provider_key,"
            "snapshot_id,status,kickoff_date,home_goals,away_goals) "
            "select id,%s,'k',%s,'finished',kickoff_date,%s,%s from soren.fixtures "
            "where id=%s", (provider, self.sync(self.now + timedelta(seconds=hg * 7 + ag)),
                            hg, ag, fid))


@pytest.fixture
def world(aconn):
    w = World(aconn)
    t = w.teams
    w.f1 = w.fixture(t[0], t[1], w.now + timedelta(days=1))
    w.f2 = w.fixture(t[2], t[3], w.now + timedelta(days=2))
    w.f_far = w.fixture(t[4], t[5], w.now + timedelta(days=10))      # beyond 7 days
    w.f_soon = w.fixture(t[6], t[7], w.now + timedelta(minutes=2))   # too close to kickoff
    return w


def live(conn):
    return run_live_forecasts(conn, "en.1", SEASON, models(), log=lambda s: None)


def rows(c, fid=None):
    q = "select * from soren.forecasts where kind='live'"
    return c.execute(q + (" and fixture_id=%s" if fid else "") + " order by id",
                     (fid,) if fid else ()).fetchall()


def test_forecasts_stored_for_next_seven_days_only(aconn, world):
    s = live(aconn)
    assert s["stale_reasons"] == [] and s["fixtures"] == 2 and s["written"] == 6
    stored = rows(aconn)
    assert {r["fixture_id"] for r in stored} == {world.f1, world.f2}
    for r in stored:
        assert r["revision"] == 1 and r["training_cutoff"] <= r["generated_at"]
        assert not r["abstained"], r["abstain_reason"]
        assert r["p_home"] + r["p_draw"] + r["p_away"] == pytest.approx(1)
        assert r["data_snapshot_refs"]["n_training"] > 0


def test_unchanged_inputs_write_nothing_new_inputs_write_a_revision(aconn, world):
    live(aconn)
    again = live(aconn)
    assert again["written"] == 0 and again["unchanged"] == 6
    # a new result arrives (a match played yesterday) -> every forecast is revised
    world.fixture(world.teams[8], world.teams[9], world.now - timedelta(days=1),
                  status="finished", score=(3, 0))
    third = live(aconn)
    assert third["written"] == 6
    r1, r2 = rows(aconn, world.f1)[0], rows(aconn, world.f1)[3]
    assert r2["revision"] == 2 and r2["supersedes_id"] == r1["id"]


def test_stale_download_abstains_new_and_keeps_existing(aconn, world):
    aconn.execute("update soren.source_snapshots set last_retrieved_at = %s",
                  (world.now - timedelta(days=2),))
    assert "more than 36 hours ago" in freshness(aconn, "en.1", SEASON, world.now)[0]
    s = live(aconn)
    assert s["written"] == 6 and s["abstained"] == 6
    assert all(r["abstained"] and "data not fresh" in r["abstain_reason"] for r in rows(aconn))
    # fresh again -> real forecasts supersede the abstentions
    world.sync(world.now + timedelta(seconds=1))
    assert live(aconn)["abstained"] == 0
    # stale again -> existing forecasts stand, nothing new is written
    aconn.execute("update soren.source_snapshots set last_retrieved_at = %s",
                  (world.now - timedelta(days=2),))
    s = live(aconn)
    assert s["written"] == 0 and s["kept_while_stale"] == 6


def test_played_match_without_result_makes_data_stale(aconn, world):
    world.fixture(world.teams[10], world.teams[11], world.now - timedelta(hours=7))
    reasons = freshness(aconn, "en.1", SEASON, world.now)
    assert len(reasons) == 1 and reasons[0].startswith("1 played match(es) still have no "
                                                       f"result ({world.teams[10]} v ")
    world.fixture(world.teams[11], world.teams[10], world.now - timedelta(hours=1))
    assert freshness(aconn, "en.1", SEASON, world.now) == reasons   # within 6h grace


def test_resolve_scores_latest_revision_and_handles_corrections(aconn, world):
    live(aconn)
    world.finish(world.f1, 2, 1)
    s = resolve(aconn, "en.1", log=lambda s: None)
    assert s == {"resolved": 1, "corrected": 0, "scored": 3}
    (res,) = aconn.execute("select * from soren.resolutions").fetchall()
    assert res["outcome"] == "home" and res["verified_by"][0]["provider"] == "fpl"
    ev = aconn.execute("select * from soren.evaluations").fetchall()
    assert all(0 <= e["rps"] <= 1 and 0 <= e["brier"] <= 2 for e in ev)
    assert resolve(aconn, "en.1", log=lambda s: None) == {"resolved": 0, "corrected": 0,
                                                          "scored": 0}
    # provider corrects the score: a new resolution supersedes, forecasts rescored
    aconn.execute("update soren.fixtures set home_goals=1, away_goals=1 where id=%s",
                  (world.f1,))
    s = resolve(aconn, "en.1", log=lambda s: None)
    assert s == {"resolved": 0, "corrected": 1, "scored": 3}
    new = aconn.execute("select * from soren.resolutions where supersedes_id is not null"
                        ).fetchone()
    assert new["outcome"] == "draw" and new["verified_by"] == []  # FPL said 2-1, not 1-1
    d = gather(aconn, "en.1")
    assert {r["n"] for r in d["score"]} == {1}   # only the current resolution counts


def test_postponed_and_unforecast_matches_are_not_resolved(aconn, world):
    live(aconn)
    aconn.execute("update soren.fixtures set status='postponed' where id=%s", (world.f2,))
    other = world.fixture(world.teams[8], world.teams[9], world.now - timedelta(days=3),
                          status="finished", score=(0, 0))
    assert resolve(aconn, "en.1", log=lambda s: None)["resolved"] == 0
    assert other


def test_live_report_shows_upcoming_and_scorecard(aconn, world):
    live(aconn)
    md = render_markdown(gather(aconn, "en.1"), "en.1", "Europe/London")
    assert f"{world.teams[0].title()} v {world.teams[1].title()}" in md
    assert "No live forecast has been resolved yet." in md
    world.finish(world.f1, 0, 2)
    resolve(aconn, "en.1", log=lambda s: None)
    md = render_markdown(gather(aconn, "en.1"), "en.1", "Europe/London")
    assert "| Matches scored |" in md and "0-2" in md
    assert "0 confirmed by two independent sources and 1 so far by one source only" in md
    assert md.rstrip().endswith("| FPL |")


def test_live_forecasts_work_inside_one_transaction(conn):
    """Production jobs use a non-autocommit connection (one transaction per job)."""
    w = World(conn)
    w.fixture(w.teams[0], w.teams[1], w.now + timedelta(days=1))
    s = live(conn)
    assert s["written"] == 3
    for r in rows(conn):
        assert r["training_cutoff"] <= r["generated_at"]


# ------------------------------------------------------------------ health check
def ran(c, job, status="succeeded", ago=timedelta(hours=1)):
    c.execute("insert into soren.agent_runs (job,trigger,status,started_at,finished_at,"
              "error_kind) values (%s,'test',%s,now()-%s,now()-%s,%s)",
              (f"{job}:en.1", status, ago, ago, None if status == "succeeded" else "network"))


def health(c):
    return {h.name: h for h in run_health(c, "en.1", SEASON, [m.version_id for m in models()])}


def test_health_passes_when_everything_ran(aconn, world):
    live(aconn)
    for job in ("ingest_current", "resolve", "forecast_live"):
        ran(aconn, job)
    h = health(aconn)
    assert all(c.ok for c in h.values()), {k: c.detail for k, c in h.items() if not c.ok}
    assert "2 match(es) in the next 48 hours, all forecast" in h["forecasts in place"].detail


def test_health_fails_on_missing_jobs_failures_and_missing_forecasts(aconn, world):
    live(aconn)
    h = health(aconn)
    assert not h["job resolve"].ok and h["job resolve"].detail == "has never succeeded"
    ran(aconn, "ingest_current", ago=timedelta(hours=40))
    ran(aconn, "resolve")
    ran(aconn, "resolve", status="failed", ago=timedelta(minutes=10))
    ran(aconn, "forecast_live")
    world.fixture(world.teams[8], world.teams[9], world.now + timedelta(hours=30))  # unforecast
    h = health(aconn)
    assert "more than 36 hours ago" in h["job ingest_current"].detail
    assert "last run failed (network)" in h["job resolve"].detail
    assert h["job forecast_live"].ok
    assert not h["forecasts in place"].ok and "3 model forecast(s) missing" in \
        h["forecasts in place"].detail


def test_health_fails_when_finished_match_is_not_scored(aconn, world):
    live(aconn)
    aconn.execute("update soren.fixtures set status='finished', home_goals=1, away_goals=0, "
                  "updated_at=now()-interval '13 hours' where id=%s", (world.f1,))
    assert not health(aconn)["results scored"].ok
    resolve(aconn, "en.1", log=lambda s: None)
    assert health(aconn)["results scored"].ok


def test_health_fails_on_stale_data(aconn, world):
    aconn.execute("update soren.source_snapshots set last_retrieved_at = now() - interval '3 days'")
    assert not health(aconn)["data fresh"].ok

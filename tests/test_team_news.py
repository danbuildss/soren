"""D-029: team news from FPL, rest days and the 'every call counts' record line."""

from datetime import timedelta

import psycopg
import pytest

from soren.db import repository as repo
from soren.errors import DataValidationError
from soren.providers import fpl
from soren.reports.live import gather
from soren.telegram import look
from tests.test_db_live import SEASON, World, live

TEAMS = [{"id": 1, "name": "Alpha"}, {"id": 2, "name": "Beta"}]


def el(pid, team=1, status="a", minutes=900, chance=None, news="", name=None, **kw):
    return {"id": pid, "team": team, "status": status, "minutes": minutes,
            "chance_of_playing_next_round": chance, "news": news,
            "web_name": name or f"P{pid}", "news_added": "2026-12-20T10:00:00Z", **kw}


def test_parse_availability_validates_and_cleans():
    boot = {"elements": [
        el(1, status="i", news="Hamstring injury -\x07 Expected back 03 Jan<script>"),
        el(2, team=99),                       # unknown team: skipped
        el(3, status="x"),                    # unknown status: skipped
        el(4, minutes=-5),                    # bad minutes: skipped
        el(5, status="d", chance=250),        # impossible chance: dropped, row kept
        "junk",
    ]}
    out = fpl.parse_availability(boot, TEAMS)
    assert [p["player_key"] for p in out] == ["1", "5"]
    assert "\x07" not in out[0]["news"] and out[0]["team"] == "Alpha"
    assert out[1]["chance_next"] is None
    with pytest.raises(DataValidationError):
        fpl.parse_availability({"teams": []}, TEAMS)


class Reg:
    def __init__(self, m):
        self.m = m

    def resolve(self, provider, value):
        return self.m[value]


@pytest.fixture
def world(aconn):
    w = World(aconn)
    live(aconn)
    return w


def _store(w, players):
    t = w.teams
    reg = Reg({"Alpha": t[0], "Beta": t[1]})
    return repo.store_availability(w.c, players, w.sid[SEASON], reg)


def test_store_only_changes_and_is_append_only(aconn, world):
    w = world
    # 10 finished league games for team 0 this season -> 900 possible minutes
    for i in range(10):
        w.fixture(w.teams[0], w.teams[2 + i % 5], w.now - timedelta(days=60 - i * 5),
                  status="finished", score=(1, 0)) if i < 5 else \
            w.fixture(w.teams[3 + i % 5], w.teams[0], w.now - timedelta(days=60 - i * 5),
                      status="finished", score=(0, 0))
    ps = fpl.parse_availability({"elements": [
        el(1, status="i", minutes=800, news="Knee injury - Unknown return date"),
        el(2, status="d", chance=50, minutes=700),
        el(3, status="i", minutes=100),        # not a regular: stored, not shown
        el(4, minutes=850)]}, TEAMS)
    assert _store(w, ps)["changed"] == 4
    assert _store(w, ps)["changed"] == 0       # nothing changed: nothing added
    ps[1]["chance_next"] = 75
    assert _store(w, ps)["changed"] == 1
    with pytest.raises(psycopg.errors.RaiseException):
        aconn.execute("delete from soren.player_availability")
    with pytest.raises(psycopg.errors.RaiseException):
        aconn.execute("update soren.player_availability set status='a'")

    fid = w.fixture(w.teams[0], w.teams[1], w.now + timedelta(days=1))
    live(aconn)   # forecasts for the new fixture
    d = gather(aconn, "en.1")
    rows = d["team_news"].get(w.teams[0], [])
    assert [r["player_name"] for r in rows] == ["P1", "P2"]
    assert rows[1]["chance_next"] == 75
    fx = next(r for r in d["upcoming"] if r["id"] == fid)
    lines = look.team_news(fx, d)
    assert "P1 (out: Knee injury)" in lines[1] and "P2 (doubtful, 75%)" in lines[1]
    assert "P3" not in "".join(lines)


def test_rest_line_and_escaping():
    from datetime import UTC, datetime
    ko = datetime(2026, 12, 26, 15, tzinfo=UTC)
    fx = {"home": "A&B", "away": "C", "kickoff_utc": ko,
          "home_last": ko - timedelta(days=3, hours=2), "away_last": ko - timedelta(days=7)}
    line = look.rest_line(fx)
    assert "A&amp;B 3 days" in line and "C 7 days" in line and "Europe" in line
    assert look.rest_line({**fx, "away_last": None}) is None


def test_player_news_is_escaped():
    r = {"player_name": "<b>X</b>", "status": "i", "chance_next": None,
         "news": "<i>Groin</i> - back soon"}
    s = look._player(r)
    assert "<b>" not in s and "&lt;b&gt;X" in s and "&lt;i&gt;Groin" in s


def test_record_says_every_call_counts(aconn, world):
    w = world
    fid = w.fixture(w.teams[0], w.teams[1], w.now + timedelta(hours=2))
    live(aconn)
    w.c.execute("update soren.fixtures set kickoff_utc=%s where id=%s",
                (w.now - timedelta(hours=3), fid))
    w.finish(fid, 2, 0)
    from soren.live.resolve import resolve
    resolve(aconn, "en.1")
    d = gather(aconn, "en.1")
    text = look.render_record(d, "Europe/London")
    assert "are counted, misses included" in text and "refuses any edit or deletion" in text


def test_gather_works_before_migration_0009(aconn, world):
    w = world
    w.fixture(w.teams[0], w.teams[1], w.now + timedelta(days=1))
    live(aconn)
    aconn.execute("alter table soren.player_availability rename to pa_hidden")
    try:
        assert gather(aconn, "en.1")["team_news"] == {}
    finally:
        aconn.execute("alter table soren.pa_hidden rename to player_availability")

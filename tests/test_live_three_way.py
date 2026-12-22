"""Live calls vs Polymarket vs bookmaker report."""

from datetime import UTC, datetime, timedelta

import pytest

from soren.evaluation.live_three_way import load, render
from soren.live.resolve import resolve
from tests.test_db_live import World, live


@pytest.fixture
def world(aconn):
    w = World(aconn)
    live(aconn)
    return w


def _market(c, w, fid, prices, window="close"):
    for i, (o, p) in enumerate(prices.items()):
        mid = c.execute(
            "insert into soren.polymarket_markets (fixture_id,outcome,market_id,token_yes,"
            "event_id,question,rules,rules_sha256,snapshot_id) values "
            "(%s,%s,%s,'t','e','q','r','h',%s) returning id",
            (fid, o, f"m{fid}{i}", w.snapshot)).fetchone()["id"]
        c.execute("insert into soren.polymarket_quotes (market_ref,fixture_id,window_name,"
                  "seen_at,minutes_to_kickoff,mid,snapshot_id) values (%s,%s,%s,now(),20,%s,%s)",
                  (mid, fid, window, p, w.snapshot))


def test_three_way_report(aconn, world):
    w, c = world, aconn
    a = w.fixture(w.teams[0], w.teams[1], w.now + timedelta(hours=2))
    b = w.fixture(w.teams[2], w.teams[3], w.now + timedelta(hours=2))
    live(c)
    _market(c, w, a, {"home": 0.55, "draw": 0.25, "away": 0.25})   # sums to 1.05
    c.execute("insert into soren.market_odds (fixture_id,provider,source,timing,odds_home,"
              "odds_draw,odds_away,margin,method,p_home,p_draw,p_away,snapshot_id) values "
              "(%s,'football_data_uk','pinnacle_closing','closing',1.8,3.8,4.5,0.02,'shin',"
              "0.54,0.25,0.21,%s)", (a, w.snapshot))
    for fid in (a, b):
        c.execute("update soren.fixtures set kickoff_utc=%s where id=%s",
                  (w.now - timedelta(hours=3), fid))
    w.finish(a, 2, 0)
    w.finish(b, 1, 1)
    resolve(c, "en.1")
    rows = load(c, "en.1")
    ra, rb = (next(r for r in rows if r["id"] == f) for f in (a, b))
    assert ra["polymarket"] == pytest.approx(0.55 / 1.05)
    assert ra["bookmaker"] == pytest.approx(0.54) and ra["soren"] is not None
    assert rb["polymarket"] is None and rb["bookmaker"] is None
    assert ra["book_source"] == "pinnacle_closing"
    md = render(rows, "en.1", datetime(2026, 12, 22, 9, tzinfo=UTC))
    assert "Over 1 matches with all three prices (of 2 resolved live calls)" in md
    assert "| 52% | 54% |" in md and "Bookmaker prices used: pinnacle_closing" in md
    assert render([], "en.1", datetime(2026, 12, 22, tzinfo=UTC)).endswith(
        "No resolved live calls yet.")


def test_average_closing_used_when_no_pinnacle(aconn, world):
    w, c = world, aconn
    a = w.fixture(w.teams[0], w.teams[1], w.now + timedelta(hours=2))
    live(c)
    _market(c, w, a, {"home": 0.5, "draw": 0.25, "away": 0.25})
    c.execute("insert into soren.market_odds (fixture_id,provider,source,timing,odds_home,"
              "odds_draw,odds_away,margin,method,p_home,p_draw,p_away,snapshot_id) values "
              "(%s,'football_data_uk','average_closing','closing',1.9,3.6,4.2,0.05,'shin',"
              "0.5,0.27,0.23,%s)", (a, w.snapshot))
    c.execute("update soren.fixtures set kickoff_utc=%s where id=%s",
              (w.now - timedelta(hours=3), a))
    w.finish(a, 1, 0)
    resolve(c, "en.1")
    r = next(r for r in load(c, "en.1") if r["id"] == a)
    assert r["bookmaker"] == pytest.approx(0.5) and r["book_source"] == "average_closing"

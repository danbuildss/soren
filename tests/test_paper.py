"""Paper positions (D-028): opened by the owner, priced from Polymarket, append-only."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import psycopg
import pytest

from soren.http import Response
from soren.live.resolve import resolve
from soren.telegram import paper
from soren.telegram.bot import poll
from tests.test_db_live import World, live
from tests.test_telegram import OWNER, FakeTelegram, ctx_for

FEE = {"rate": 0.05, "exponent": 1, "takerOnly": True}


def test_parse_and_fee():
    assert paper.parse("Arsenal win 10") == ("Arsenal", "win", 10.0)
    assert paper.parse("  Man   City  draw $2.50 ") == ("Man City", "draw", 2.5)
    assert paper.parse("Arsenal win 101").startswith("The paper stake must be between")
    assert paper.parse("Arsenal win 0.5").startswith("The paper stake must be between")
    assert paper.parse("Arsenal lose 10") == paper.USAGE
    assert paper.parse("Arsenal win ten") == paper.USAGE
    assert paper.fee(FEE, 25, 0.4) == pytest.approx(0.3)
    assert paper.fee(None, 25, 0.4) == 0 and paper.fee({"rate": "x"}, 25, 0.4) == 0


def book(ask=0.40, size=100.0):
    body = {"bids": [{"price": f"{ask - 0.02:.2f}", "size": "50"}],
            "asks": [{"price": f"{ask:.2f}", "size": str(size)}], "hash": "h"}
    raw = json.dumps(body).encode()
    return lambda token: Response(200, raw, {}, f"https://clob.test/book?{token}",
                                  datetime.now(UTC))


def broken(token):
    raise httpx.ConnectError("down")


@pytest.fixture
def world(aconn):
    w = World(aconn)
    w.f1 = w.fixture(w.teams[0], w.teams[1], w.now + timedelta(days=1))
    live(aconn)
    w.markets = {}
    for o in ("home", "draw", "away"):
        w.markets[o] = aconn.execute(
            "insert into soren.polymarket_markets (fixture_id,outcome,market_id,token_yes,"
            "event_id,question,rules,rules_sha256,fee_schedule,snapshot_id) values "
            "(%s,%s,%s,%s,'e','q','r','h',%s,%s) returning id",
            (w.f1, o, f"m-{o}", f"tok-{o}", json.dumps(FEE), w.snapshot)).fetchone()["id"]
    return w


_ids = iter(range(5000, 6000))


def say(aconn, text, fetch):
    tg = FakeTelegram()
    tg.next_id = next(_ids) * 10    # a new update id for every message
    tg.message(OWNER, text)
    ctx = ctx_for(aconn)
    ctx.fetch_book = fetch
    poll(tg.api(), ctx)
    return tg.sent[-1][1]


def stored(aconn):
    return aconn.execute("select * from soren.paper_positions order by id").fetchall()


@pytest.mark.db
def test_open_settle_and_show(aconn, world):
    w = world
    reply = say(aconn, "/paper Team-A win 10", book(0.40))
    assert "Paper position opened" in reply and "25.00 shares" in reply
    assert "Paper only" in reply
    (p,) = stored(aconn)
    assert p["outcome"] == "home" and p["entry_source"] == "live_book"
    assert float(p["entry_price"]) == 0.4 and float(p["fee_usd"]) == pytest.approx(0.3)
    assert "Team-A v Team-B: Team-A win, $10" in say(aconn, "/paper", book())

    say(aconn, "/paper Team-B win 5", book(0.30))
    say(aconn, "/paper Team-A draw 4", book(0.25, size=3))
    assert [r["outcome"] for r in stored(aconn)] == ["home", "away", "draw"]

    aconn.execute("insert into soren.polymarket_quotes (market_ref,fixture_id,window_name,"
                  "seen_at,minutes_to_kickoff,best_ask,snapshot_id) values (%s,%s,'close',"
                  "now(),20,0.45,%s)", (w.markets["home"], w.f1, w.snapshot))
    aconn.execute("update soren.fixtures set kickoff_utc=%s where id=%s",
                  (w.now - timedelta(hours=3), w.f1))
    w.finish(w.f1, 2, 0)
    resolve(aconn, "en.1")
    out = say(aconn, "/papers", book())
    assert "Settled: 3, won 1" in out
    assert "won +$14.70; beat the close by 5.0 pts" in out       # 25 - 10 - 0.30
    assert "lost -$5.17" in out and "every position is counted" in out.lower()
    assert "No open paper positions" in say(aconn, "/paper", book())


@pytest.mark.db
def test_thin_book_is_flagged(aconn, world):
    assert "Only 3 shares were offered" in say(aconn, "/paper Team-A draw 4", book(0.25, 3))


@pytest.mark.db
def test_refusals_store_nothing(aconn, world):
    assert "between $1 and $100" in say(aconn, "/paper Team-A win 500", book())
    assert "no stored price is under 30 minutes old" in say(aconn, "/paper Team-A win 10",
                                                             broken)
    assert "don't know a team" in say(aconn, "/paper Nobody win 10", book())
    aconn.execute("delete from soren.polymarket_quotes")
    assert stored(aconn) == []


@pytest.mark.db
def test_fresh_stored_price_is_used_when_the_live_read_fails(aconn, world):
    w = world
    aconn.execute("insert into soren.polymarket_quotes (market_ref,fixture_id,window_name,"
                  "seen_at,minutes_to_kickoff,best_ask,snapshot_id) values (%s,%s,'t3h',"
                  "now() - interval '10 minutes',180,0.5,%s)",
                  (w.markets["home"], w.f1, w.snapshot))
    assert "the live read failed" in say(aconn, "/paper Team-A win 10", broken)
    (p,) = stored(aconn)
    assert p["entry_source"] == "stored_quote" and float(p["entry_price"]) == 0.5


@pytest.mark.db
def test_positions_cannot_be_changed_or_opened_after_kickoff(aconn, world):
    w = world
    say(aconn, "/paper Team-A win 10", book())
    with pytest.raises(psycopg.Error):
        aconn.execute("update soren.paper_positions set stake_usd=1")
    with pytest.raises(psycopg.Error):
        aconn.execute("delete from soren.paper_positions")
    with pytest.raises(psycopg.Error):
        aconn.execute(
            "insert into soren.paper_positions (user_id,fixture_id,outcome,market_ref,"
            "stake_usd,entry_price,entry_seen_at,entry_source,shares,snapshot_id,opened_at) "
            "values (1,%s,'home',%s,10,0.4,%s,'live_book',25,%s,%s)",
            (w.f1, w.markets["home"], w.now + timedelta(days=2), w.snapshot,
             w.now + timedelta(days=2)))

"""D-023 discovery probe against a fake Polymarket (no network)."""

import json

import httpx

from soren.http import Budget
from soren.providers import polymarket as pm

SPORTS = [{"sport": "nba", "series": "1"}, {"sport": "cricipl", "series": "2"},
          {"sport": "epl", "series": "10188", "tags": "1,82", "resolution": "https://x"}]
MARKET = {"question": "Will Arsenal win?", "outcomes": '["Yes", "No"]',
          "outcomePrices": '["0.61", "0.39"]', "clobTokenIds": '["tok1", "tok2"]',
          "bestBid": 0.6, "bestAsk": 0.62, "sportsMarketType": "moneyline",
          "description": "Resolves Yes if Arsenal win in regulation time (90 minutes)."}
PROPS = {"title": "Arsenal FC vs. Chelsea FC - Player Props", "markets": []}
EVENT = {"title": "Arsenal vs. Manchester United", "startDate": "2026-12-01T00:00:00Z",
         "startTime": "2026-12-20T16:30:00Z",
         "gameStartTime": "2026-12-20 16:30:00+00", "markets": [MARKET]}
BOOK = {"bids": [{"price": "0.58", "size": "10"}, {"price": "0.60", "size": "50"}],
        "asks": [{"price": "0.65", "size": "5"}, {"price": "0.62", "size": "40"}]}


def handler(seen):
    def h(req: httpx.Request):
        seen.append(req)
        if req.url.path == "/sports":
            return httpx.Response(200, json=SPORTS)
        if req.url.path == "/events":
            if req.url.params.get("closed") == "true":
                return httpx.Response(200, json=[PROPS, EVENT])
            assert req.url.params["series_id"] == "10188"  # exact 'epl', not cricket
            return httpx.Response(200, json=[PROPS, EVENT])
        if req.url.path == "/v2/prices-history":
            return httpx.Response(200, json={"data": [{"timestamp": 1, "price": 0.5},
                                                      {"timestamp": 2, "price": 0.6}]})
        if req.url.path == "/book":
            assert req.url.params["token_id"] == "tok1"
            return httpx.Response(200, json=BOOK)
        return httpx.Response(404)
    return h


def test_probe_finds_epl_series_events_and_best_prices():
    seen, lines = [], []
    client = pm.make_client(Budget(pm.PROVIDER, 40), transport=httpx.MockTransport(handler(seen)))
    s = pm.probe(client, log=lines.append)
    assert s["events"] == 2 and s["match_events"] == 1  # props are not a match result
    assert [e["series"] for e in s["epl_sports_entries"]] == ["10188"]
    # newest, oldest and middle closed match (all the same here): 4 reads of 2 points each
    assert s["closed_match_events_seen"] == 1 and s["history_points"] == 24
    # best bid is the highest, best ask the lowest, whatever order the book arrives in
    assert s["sample_book"]["bids"][0]["price"] == "0.60"
    assert s["sample_book"]["asks"][0]["price"] == "0.62"
    out = "\n".join(lines)
    assert "Arsenal vs. Manchester United" in out and "regulation time" in out
    assert all(r.method == "GET" for r in seen)  # read-only


def test_refused_price_history_is_logged_not_fatal():
    seen, lines = [], []

    def h(req):
        if req.url.path == "/v2/prices-history":
            return httpx.Response(410)
        return handler(seen)(req)

    client = pm.make_client(Budget(pm.PROVIDER, 30), transport=httpx.MockTransport(h))
    s = pm.probe(client, log=lines.append)
    assert "history_points" not in s and s["match_events"] == 1
    assert sum("refused" in x for x in lines) == 12  # 4 reads x 3 sampled matches


def test_side_events_are_not_match_results():
    assert pm.is_match_event({"title": "Hull City AFC vs. Tottenham Hotspur FC"})
    for t in ("Hull City AFC vs. Tottenham Hotspur FC - More Markets",
              "Coventry City FC vs. Aston Villa FC - First Team to Score",
              "EPL: 2027 Champion"):
        assert not pm.is_match_event({"title": t})


def test_string_encoded_lists_are_parsed():
    assert pm._list('["Yes", "No"]') == ["Yes", "No"]
    assert pm._list("not json") == [] and pm._list(None) == []
    assert json.loads(json.dumps(pm._list(["a"]))) == ["a"]


# ---------------------------------------------------------------- collector (D-023)

from datetime import UTC, datetime, timedelta  # noqa: E402

import pytest  # noqa: E402

from soren.errors import ProviderError  # noqa: E402

NOW = datetime(2026, 12, 14, 17, 0, tzinfo=UTC)
KICK = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)


def mkt(mid, group, question, tokens=("y", "n")):
    return {"id": mid, "conditionId": f"c{mid}", "sportsMarketType": "moneyline",
            "groupItemTitle": group, "question": question, "outcomes": '["Yes", "No"]',
            "clobTokenIds": json.dumps([f"{tokens[0]}{mid}", f"{tokens[1]}{mid}"]),
            "description": "If Hull City AFC wins, this market will resolve to Yes.",
            "gameStartTime": "2026-12-14 20:00:00+00",
            "feeSchedule": {"rate": 0.05, "takerOnly": True}}


HULL_TOT = {"id": "e1", "slug": "epl-hul-tot-2026-12-14",
            "title": "Hull City AFC vs. Tottenham Hotspur FC", "markets": [
                mkt("1", "Hull City AFC", "Will Hull City AFC win on 2026-12-14?"),
                mkt("2", "Draw (Hull City AFC vs. Tottenham Hotspur FC)",
                    "Will Hull City AFC vs. Tottenham Hotspur FC end in a draw?"),
                mkt("3", "Tottenham Hotspur FC", "Will Tottenham Hotspur FC win on 2026-12-14?"),
            ]}
SIDE = {"id": "e2", "title": "Hull City AFC vs. Tottenham Hotspur FC - More Markets",
        "markets": []}
UNKNOWN = {"id": "e3", "title": "Wrexham AFC vs. Arsenal FC", "markets": []}


def test_link_event_maps_home_draw_away_by_exact_names(registry):
    ms, why = pm.link_event(HULL_TOT, registry)
    assert why is None
    assert [(m.outcome, m.token_yes) for m in ms] == [("home", "y1"), ("draw", "y2"),
                                                      ("away", "y3")]
    assert ms[0].home_team_id == "hull-city" and ms[0].away_team_id == "tottenham-hotspur"
    assert ms[0].game_start_utc == KICK


def test_link_event_never_guesses(registry):
    _, why = pm.link_event(UNKNOWN, registry)
    assert "unknown team" in why
    two = {**HULL_TOT, "markets": HULL_TOT["markets"][:2]}
    assert "expected home/draw/away" in pm.link_event(two, registry)[1]


def test_book_quote_best_prices_and_depth():
    q = pm.book_quote({"bids": [{"price": "0.19", "size": "10"}, {"price": "0.20", "size": "5"},
                                {"price": "0.17", "size": "99"}],
                       "asks": [{"price": "0.23", "size": "7"}, {"price": "0.21", "size": "3"}],
                       "last_trade_price": "0.21", "hash": "h"})
    assert (q["best_bid"], q["best_ask"], q["mid"]) == (0.20, 0.21, 0.205)
    assert (q["bid_size"], q["ask_size"]) == (5, 3)
    assert (q["bid_depth_2c"], q["ask_depth_2c"]) == (15, 10)  # 0.17 and nothing beyond
    empty = pm.book_quote({"bids": [], "asks": []})
    assert empty["mid"] is None and empty["bid_depth_2c"] is None
    with pytest.raises(ProviderError):
        pm.book_quote([])


def test_windows():
    assert pm.window_for(1440) == "t24h" and pm.window_for(1500) is None
    assert pm.window_for(180) == "t3h" and pm.window_for(100) is None
    assert pm.window_for(45) == "t1h" and pm.window_for(10) == "close"
    assert pm.window_for(0) is None  # kicked off: in-play prices are not stored


class World:
    def __init__(self, c):
        from soren.config import get_competition

        self.c = c
        self.comp = get_competition("en.1")
        c.execute("insert into soren.competitions values ('en.1','EPL','England','league',"
                  "'Europe/London',true)")
        sid = c.execute("insert into soren.seasons (competition_code,label) "
                        "values ('en.1','2026-27') returning id").fetchone()["id"]
        for t in ("hull-city", "tottenham-hotspur", "arsenal", "chelsea"):
            c.execute("insert into soren.teams (id,name) values (%s,%s)", (t, t))
        self.fid = c.execute(
            "insert into soren.fixtures (competition_code,season_id,home_team_id,away_team_id,"
            "kickoff_date,kickoff_utc,status) values ('en.1',%s,'hull-city',"
            "'tottenham-hotspur',%s,%s,'scheduled') returning id",
            (sid, KICK.date(), KICK)).fetchone()["id"]
        c.execute(
            "insert into soren.fixtures (competition_code,season_id,home_team_id,away_team_id,"
            "kickoff_date,kickoff_utc,status) values ('en.1',%s,'arsenal','chelsea',%s,%s,"
            "'scheduled')", (sid, (KICK + timedelta(hours=3)).date(), KICK + timedelta(hours=3)))
        self.requests: list[httpx.Request] = []

    def client(self, events):
        def h(req):
            self.requests.append(req)
            if req.url.path == "/events":
                return httpx.Response(200, json=events)
            if req.url.path == "/book":
                return httpx.Response(200, json={
                    "bids": [{"price": "0.20", "size": "100"}],
                    "asks": [{"price": "0.21", "size": "50"}], "hash": req.url.params["token_id"]})
            return httpx.Response(404)
        return pm.make_client(Budget(pm.PROVIDER, 50), transport=httpx.MockTransport(h))


def test_collect_links_and_stores_each_window_once(aconn, registry):
    from soren.jobs.collect_polymarket import collect

    w = World(aconn)
    s = collect(aconn, w.client([HULL_TOT, SIDE, UNKNOWN]), w.comp, registry, now=NOW,
                log=lambda _: None)
    assert s["linked"] == 1 and s["new_markets"] == 3 and s["quotes"] == 3  # 180 min: t3h
    assert s["no_market_yet"] == 1  # Arsenal v Chelsea has no Polymarket event here
    assert any("unknown team" in u for u in s["unlinked"])
    rows = aconn.execute(
        "select m.outcome, q.window_name, q.best_bid, q.best_ask, q.mid, q.minutes_to_kickoff "
        "from soren.polymarket_quotes q join soren.polymarket_markets m on m.id=q.market_ref "
        "order by m.outcome").fetchall()
    assert [r["outcome"] for r in rows] == ["away", "draw", "home"]
    assert all(r["window_name"] == "t3h" and float(r["mid"]) == 0.205 for r in rows)
    assert float(rows[0]["minutes_to_kickoff"]) == 180.0

    # Same window again: nothing new is read or stored.
    w.requests.clear()
    s2 = collect(aconn, w.client([HULL_TOT]), w.comp, registry, now=NOW + timedelta(minutes=15),
                 log=lambda _: None)
    assert s2["quotes"] == 0 and s2["new_markets"] == 0
    assert [r.url.path for r in w.requests] == ["/events"]

    # Later window: three more prices.
    s3 = collect(aconn, w.client([HULL_TOT]), w.comp, registry,
                 now=KICK - timedelta(minutes=10), log=lambda _: None)
    assert s3["quotes"] == 3
    with pytest.raises(Exception, match="append-only|not allowed|forbid"):
        aconn.execute("update soren.polymarket_quotes set mid=0.5")


def test_collect_makes_no_request_without_a_match_soon(aconn, registry):
    from soren.jobs.collect_polymarket import collect

    w = World(aconn)
    s = collect(aconn, w.client([HULL_TOT]), w.comp, registry,
                now=KICK + timedelta(days=3), log=lambda _: None)
    assert s["upcoming"] == 0 and w.requests == []


def test_collect_workflow_trigger_is_allowed():
    """Run 49167846740 failed: the workflow passed a trigger agent_runs does not allow."""
    import re
    from pathlib import Path

    wf = Path(__file__).parents[1] / ".github/workflows/polymarket-collect.yml"
    sql = (Path(__file__).parents[1] / "migrations/0001_foundation.sql").read_text()
    allowed = set(re.findall(r"'(\w+)'", re.search(r"trigger in \(([^)]*)\)", sql).group(1)))
    used = re.findall(r"--trigger (\w+)", wf.read_text())
    assert used and set(used) <= allowed

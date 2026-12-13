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
        if req.url.path == "/prices-history":
            return httpx.Response(200, json={"history": [{"t": 1, "p": 0.5}, {"t": 2, "p": 0.6}]})
        if req.url.path == "/book":
            assert req.url.params["token_id"] == "tok1"
            return httpx.Response(200, json=BOOK)
        return httpx.Response(404)
    return h


def test_probe_finds_epl_series_events_and_best_prices():
    seen, lines = [], []
    client = pm.make_client(Budget(pm.PROVIDER, 15), transport=httpx.MockTransport(handler(seen)))
    s = pm.probe(client, log=lines.append)
    assert s["events"] == 2 and s["match_events"] == 1  # props are not a match result
    assert [e["series"] for e in s["epl_sports_entries"]] == ["10188"]
    assert s["closed_match_events_seen"] == 1 and s["history_points"] == 2
    # best bid is the highest, best ask the lowest, whatever order the book arrives in
    assert s["sample_book"]["bids"][0]["price"] == "0.60"
    assert s["sample_book"]["asks"][0]["price"] == "0.62"
    out = "\n".join(lines)
    assert "Arsenal vs. Manchester United" in out and "regulation time" in out
    assert all(r.method == "GET" for r in seen)  # read-only


def test_refused_price_history_is_logged_not_fatal():
    seen, lines = [], []

    def h(req):
        if req.url.path == "/prices-history":
            return httpx.Response(410)
        return handler(seen)(req)

    client = pm.make_client(Budget(pm.PROVIDER, 30), transport=httpx.MockTransport(h))
    s = pm.probe(client, log=lines.append)
    assert "history_points" not in s and s["match_events"] == 1
    assert sum("refused" in x for x in lines) == 3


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

"""D-023 discovery probe against a fake Polymarket (no network)."""

import json

import httpx

from soren.http import Budget
from soren.providers import polymarket as pm

SPORTS = [{"sport": "nba", "series": "1"},
          {"sport": "epl", "series": "10188", "tags": "1,82", "resolution": "https://x"}]
MARKET = {"question": "Will Arsenal win?", "outcomes": '["Yes", "No"]',
          "outcomePrices": '["0.61", "0.39"]', "clobTokenIds": '["tok1", "tok2"]',
          "bestBid": 0.6, "bestAsk": 0.62, "sportsMarketType": "moneyline",
          "description": "Resolves Yes if Arsenal win in regulation time (90 minutes)."}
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
            assert req.url.params["series_id"] == "10188"
            return httpx.Response(200, json=[EVENT])
        if req.url.path == "/book":
            assert req.url.params["token_id"] == "tok1"
            return httpx.Response(200, json=BOOK)
        return httpx.Response(404)
    return h


def test_probe_finds_epl_series_events_and_best_prices():
    seen, lines = [], []
    client = pm.make_client(Budget(pm.PROVIDER, 15), transport=httpx.MockTransport(handler(seen)))
    s = pm.probe(client, log=lines.append)
    assert s["events"] == 1 and s["epl_sports_entries"][0]["series"] == "10188"
    # best bid is the highest, best ask the lowest, whatever order the book arrives in
    assert s["sample_book"]["bids"][0]["price"] == "0.60"
    assert s["sample_book"]["asks"][0]["price"] == "0.62"
    out = "\n".join(lines)
    assert "Arsenal vs. Manchester United" in out and "regulation time" in out
    assert all(r.method == "GET" for r in seen)  # read-only


def test_string_encoded_lists_are_parsed():
    assert pm._list('["Yes", "No"]') == ["Yes", "No"]
    assert pm._list("not json") == [] and pm._list(None) == []
    assert json.loads(json.dumps(pm._list(["a"]))) == ["a"]

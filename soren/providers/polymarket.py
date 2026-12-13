"""Polymarket public read endpoints (D-023). Read-only: no account, key, order or wallet code.

Gamma API (events, markets, sports metadata) and the CLOB order-book read. Everything the
API returns is untrusted data: it is parsed and checked, never followed as instructions.

This module starts with a discovery probe: it lists what Polymarket publishes for the
Premier League (sports metadata, events, markets, outcomes, resolution text, one order
book) so the collector's parser and name table are written against real responses.
Nothing is stored by the probe.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from soren.errors import ProviderError
from soren.http import Budget, ProviderClient

PROVIDER = "polymarket"
GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
EPL_WORDS = ("epl", "premier league", "english premier")
PAGE = 100
MAX_PAGES = 5


def make_client(budget: Budget, **kw) -> ProviderClient:
    # Full URLs are passed per call (two hosts), so no base_url.
    return ProviderClient(PROVIDER, budget, **kw)


def _list(value) -> list:
    """Gamma returns some arrays as JSON strings (outcomes, outcomePrices, clobTokenIds)."""
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            v = json.loads(value)
        except json.JSONDecodeError:
            return []
        return v if isinstance(v, list) else []
    return []


def _clip(text, n: int = 300) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= n else s[:n] + "…"


def _is_epl(entry: dict) -> bool:
    hay = " ".join(str(entry.get(k) or "") for k in
                   ("sport", "label", "name", "title", "slug", "series")).lower()
    return any(w in hay for w in EPL_WORDS)


def _events(client: ProviderClient, params: dict) -> list[dict]:
    out: list[dict] = []
    for page in range(MAX_PAGES):
        body = client.get(f"{GAMMA}/events", params={**params, "limit": PAGE,
                                                     "offset": page * PAGE}).json()
        items = body.get("data", body.get("events")) if isinstance(body, dict) else body
        if not isinstance(items, list):
            raise ProviderError(PROVIDER, "parse", "events: expected a list")
        out.extend(e for e in items if isinstance(e, dict))
        more = body.get("has_more") if isinstance(body, dict) else None
        if not items or (more is False) or (more is None and len(items) < PAGE):
            break
    return out


def probe(client: ProviderClient, *, log: Callable[[str], None] = print,
          sample_events: int = 3) -> dict:
    """List Polymarket's Premier League match markets as published. Stores nothing."""
    summary: dict = {}
    sports = client.get(f"{GAMMA}/sports").json()
    sports = sports if isinstance(sports, list) else []
    epl = [s for s in sports if isinstance(s, dict) and _is_epl(s)]
    summary["sports_entries"] = len(sports)
    summary["epl_sports_entries"] = [{k: s.get(k) for k in
                                      ("sport", "series", "tags", "resolution")} for s in epl]
    log(f"sports metadata: {len(sports)} entries; Premier League: "
        f"{json.dumps(summary['epl_sports_entries'])[:800]}")
    if sports and not epl:
        log("sports keys seen: " + ", ".join(sorted({k for s in sports[:5]
                                                     if isinstance(s, dict) for k in s})))

    events: list[dict] = []
    series = [str(s.get("series")) for s in epl if s.get("series")]
    for sid in series[:2]:
        events += _events(client, {"series_id": sid, "active": "true", "closed": "false"})
    if not events:
        log("no events by series; trying the 'EPL' tag slug")
        events = _events(client, {"tag_slug": "epl", "active": "true", "closed": "false"})
    summary["events"] = len(events)
    log(f"open Premier League events found: {len(events)}")
    for e in events[:40]:
        log(f"  - {_clip(e.get('title'), 90)} | start {e.get('startDate')} | "
            f"game start {e.get('gameStartTime') or e.get('eventDate')} | "
            f"markets {len(e.get('markets') or [])}")

    token = None
    for e in events[:sample_events]:
        log(f"\nEVENT {_clip(e.get('title'), 120)}")
        log(f"  event keys: {', '.join(sorted(e))}")
        for m in (e.get("markets") or [])[:6]:
            if not isinstance(m, dict):
                continue
            tokens = _list(m.get("clobTokenIds"))
            token = token or (tokens[0] if tokens else None)
            log(f"  MARKET {_clip(m.get('question'), 120)}")
            log(f"    type={m.get('sportsMarketType')} outcomes={_list(m.get('outcomes'))} "
                f"prices={_list(m.get('outcomePrices'))} bestBid={m.get('bestBid')} "
                f"bestAsk={m.get('bestAsk')} lastTrade={m.get('lastTradePrice')} "
                f"liquidity={m.get('liquidityNum') or m.get('liquidity')} "
                f"volume={m.get('volumeNum') or m.get('volume')} "
                f"fees={m.get('feesEnabled')}/{m.get('makerBaseFee')}/{m.get('takerBaseFee')}")
            log(f"    rules: {_clip(m.get('description'), 400)}")
        if e.get("markets"):
            log(f"  market keys: {', '.join(sorted(e['markets'][0]))}")

    if token:
        book = client.get(f"{CLOB}/book", params={"token_id": token}).json()
        bids = book.get("bids") or [] if isinstance(book, dict) else []
        asks = book.get("asks") or [] if isinstance(book, dict) else []
        # Best prices: bids highest first, asks lowest first, whatever order they arrive in.
        top_b = sorted(bids, key=lambda b: -float(b.get("price", 0)))[:3]
        top_a = sorted(asks, key=lambda a: float(a.get("price", 9)))[:3]
        summary["sample_book"] = {"bids": top_b, "asks": top_a}
        log(f"\nsample order book: {len(bids)} bids, {len(asks)} asks; best bids {top_b}; "
            f"best asks {top_a}; keys {', '.join(sorted(book)) if isinstance(book, dict) else ''}")
    summary["requests"] = len(client.records)
    return summary

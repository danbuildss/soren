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
EPL_SPORT_CODES = ("epl",)  # Gamma /sports codes; "premier league" also matches cricket (IPL)
# Words that mark side markets of a match (props, corners), not the 1X2 result.
SIDE_WORDS = ("player props", "corners", "cards", "goalscorer", "both teams", "halftime",
              "half time", "exact score", "total goals", "o/u", "over/under", "spread")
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
    return str(entry.get("sport") or "").lower() in EPL_SPORT_CODES


def is_match_event(e: dict) -> bool:
    """A single match (title like 'Arsenal FC vs. Chelsea FC'), not a side market."""
    # Polymarket names side events "<match> - More Markets", "- First Team to Score", ...
    t = str(e.get("title") or "").lower()
    return " vs" in t and " - " not in t and not any(w in t for w in SIDE_WORDS)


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

    codes = sorted({str(x.get("sport")) for x in sports if isinstance(x, dict)})
    soccer_like = [c for c in codes if any(k in c for k in ("ep", "pl", "uc", "eng"))]
    log(f"sport codes containing ep/pl/uc/eng: {', '.join(soccer_like)[:1500]}")

    events: list[dict] = []
    series = [str(x.get("series")) for x in epl if x.get("series")]
    for sid in series[:2]:
        events += _events(client, {"series_id": sid, "active": "true", "closed": "false"})
    log(f"events in the 'epl' sport series {series}: {len(events)}")
    if not any(is_match_event(e) for e in events):
        tagged = _events(client, {"tag_slug": "epl", "active": "true", "closed": "false"})
        log(f"events with tag 'epl': {len(tagged)}")
        events += tagged
    matches = [e for e in events if is_match_event(e)]
    summary["events"] = len(events)
    summary["match_events"] = len(matches)
    log(f"open events: {len(events)}; single-match result events: {len(matches)}")
    for e in matches[:30]:
        log(f"  - {_clip(e.get('title'), 90)} | game start "
            f"{e.get('gameStartTime') or e.get('eventDate') or e.get('endDate')} | "
            f"markets {len(e.get('markets') or [])} | slug {e.get('slug')}")

    token = None
    for e in matches[:sample_events]:
        log(f"\nMATCH EVENT {_clip(e.get('title'), 120)}")
        log(f"  event keys: {', '.join(sorted(e))}")
        log(f"  eventMetadata: {_clip(json.dumps(e.get('eventMetadata')), 300)}")
        for m in (e.get("markets") or [])[:6]:
            if not isinstance(m, dict):
                continue
            tokens = _list(m.get("clobTokenIds"))
            token = token or (tokens[0] if tokens else None)
            log(f"  MARKET {_clip(m.get('question'), 120)} | group {m.get('groupItemTitle')}")
            log(f"    type={m.get('sportsMarketType')} outcomes={_list(m.get('outcomes'))} "
                f"prices={_list(m.get('outcomePrices'))} bestBid={m.get('bestBid')} "
                f"bestAsk={m.get('bestAsk')} lastTrade={m.get('lastTradePrice')} "
                f"liquidity={m.get('liquidityNum') or m.get('liquidity')} "
                f"volume={m.get('volumeNum') or m.get('volume')} "
                f"fees={m.get('feesEnabled')}/{m.get('feeType')}/{m.get('makerBaseFee')}/"
                f"{m.get('takerBaseFee')} "
                f"feeSchedule={_clip(json.dumps(m.get('feeSchedule')), 200)}")
            log(f"    gameStartTime={m.get('gameStartTime')} endDate={m.get('endDate')}")
            log(f"    rules: {_clip(m.get('description'), 700)}")

    # Past matches: can prices before kickoff be read back afterwards?
    where = {"series_id": series[0]} if series else {"tag_slug": "epl"}
    closed = [e for e in _events(client, {**where, "closed": "true",
                                          "order": "endDate", "ascending": "false"})
              if is_match_event(e)]
    summary["closed_match_events_seen"] = len(closed)
    log(f"\nclosed single-match events seen: {len(closed)}")
    for e in closed[:1]:
        m = next((m for m in e.get("markets") or [] if _list(m.get("clobTokenIds"))), None)
        if not m:
            continue
        tok = _list(m["clobTokenIds"])[0]
        start = e.get("startTime") or m.get("gameStartTime") or e.get("endDate")
        log(f"\npast match: {_clip(e.get('title'), 80)} | start {start} | "
            f"market '{_clip(m.get('question'), 80)}' | token {str(tok)[:12]}…")
        tries = [{"market": tok, "interval": "max", "fidelity": 60},
                 {"market": tok, "interval": "1w", "fidelity": 60},
                 {"market": tok, "interval": "all"}]
        for params in tries:
            try:
                hist = client.get(f"{CLOB}/prices-history", params=params).json()
            except ProviderError as err:  # e.g. HTTP 410 for closed markets
                log(f"  prices-history {params}: refused ({err})")
                continue
            pts = hist.get("history") if isinstance(hist, dict) else None
            summary["history_points"] = len(pts or [])
            log(f"  prices-history {params}: {len(pts or [])} points; "
                f"first {(pts or [None])[0]}; last {(pts or [None])[-1]}")
            break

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

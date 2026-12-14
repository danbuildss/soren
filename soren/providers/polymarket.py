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
from dataclasses import dataclass
from datetime import UTC, datetime

from soren.errors import ProviderError, UnknownTeamError
from soren.http import Budget, ProviderClient, Response
from soren.identity import TeamRegistry

PROVIDER = "polymarket"
GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
DATA_API = "https://data-api.polymarket.com"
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


def token_ids(m: dict) -> list:
    """Yes/No token ids: `clobTokenIds`, or `positionIds` on Protocol V2 markets."""
    return _list(m.get("clobTokenIds")) or _list(m.get("positionIds"))


def _events(client: ProviderClient, params: dict, max_pages: int = MAX_PAGES) -> list[dict]:
    out: list[dict] = []
    for page in range(max_pages):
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
            tokens = token_ids(m)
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

    # Past matches: can prices before kickoff be read back afterwards? CLOB
    # /prices-history was retired on 2026-12-11 (HTTP 410); the Data API v2 replaces it.
    where = {"series_id": series[0]} if series else {"tag_slug": "epl"}
    newest = [e for e in _events(client, {**where, "closed": "true", "order": "startTime",
                                          "ascending": "false"}) if is_match_event(e)]
    oldest = [e for e in _events(client, {**where, "closed": "true", "order": "startTime",
                                          "ascending": "true"}, max_pages=1)
              if is_match_event(e)]
    summary["closed_match_events_seen"] = len(newest)
    log(f"\nclosed single-match events seen: {len(newest)}; oldest in series: "
        + ", ".join(f"{_clip(e.get('title'), 50)} ({e.get('startTime')})" for e in oldest[:3]))
    samples = newest[:1] + oldest[:1] + newest[len(newest) // 2:len(newest) // 2 + 1]
    for e in samples:
        m = next((m for m in e.get("markets") or [] if token_ids(m)), None)
        start = _parse_time(e.get("startTime")) or _parse_time(m and m.get("gameStartTime"))
        if not m or not start:
            continue
        tok = token_ids(m)[0]
        ko = int(start.timestamp())
        log(f"\npast match: {_clip(e.get('title'), 80)} | start {start:%Y-%m-%d %H:%M} UTC | "
            f"'{_clip(m.get('question'), 70)}' | final prices {_list(m.get('outcomePrices'))}")
        tries = [{"token_id": tok, "as_of": ko - 60}, {"token_id": tok, "as_of": ko - 3600},
                 {"token_id": tok, "as_of": ko - 86400},
                 {"token_id": tok, "start": ko - 7200, "end": ko}]
        for params in tries:
            try:
                hist = client.get(f"{DATA_API}/v2/prices-history", params=params).json()
            except ProviderError as err:
                log(f"  v2 prices-history {params}: refused ({err})")
                continue
            pts = hist.get("data") if isinstance(hist, dict) else None
            summary["history_points"] = summary.get("history_points", 0) + len(pts or [])
            show = {k: v for k, v in params.items() if k != "token_id"}
            log(f"  v2 prices-history {show}: {len(pts or [])} points; "
                f"first {(pts or [None])[0]}; last {(pts or [None])[-1]}")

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


# ---------------------------------------------------------------- collector (D-023)

# Polymarket's EPL series id, from /sports (probe runs 49165995907, 49166408527).
EPL_SERIES = "10188"
# Snapshot windows before kickoff: (name, upper, lower) in minutes; a quote is taken by
# the first run with lower < minutes_to_kickoff <= upper. The collector runs every 15
# minutes, so each window is wider than that.
WINDOWS = (("t24h", 1440, 1320), ("t3h", 180, 120), ("t1h", 60, 30), ("close", 20, 0))
LOOKAHEAD_MINUTES = 1440 + 60
DEPTH_CENTS = 0.02


@dataclass(frozen=True)
class LinkedMarket:
    event_id: str
    event_slug: str | None
    home_team_id: str
    away_team_id: str
    outcome: str  # home / draw / away
    market_id: str
    condition_id: str | None
    token_yes: str
    question: str
    rules: str
    game_start_utc: datetime | None
    fee_schedule: dict | None
    settled_yes: float | None = None  # final "Yes" price of a closed market (1 or 0)


def window_for(minutes_to_kickoff: float) -> str | None:
    for name, upper, lower in WINDOWS:
        if lower < minutes_to_kickoff <= upper:
            return name
    return None


def _parse_time(value) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    v = value.strip().replace("Z", "+00:00").replace(" ", "T", 1)
    if v.endswith("+00"):
        v += ":00"
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        return None
    return dt.astimezone(UTC) if dt.tzinfo else None


def _group_of(m: dict, history: bool) -> str:
    """The market's side as Polymarket labels it. Older (2025-26) markets may lack
    `groupItemTitle`; then the question 'Will <team> win on <date>?' or '... draw ...'
    is read instead (history only)."""
    group = str(m.get("groupItemTitle") or "")
    if group or not history:
        return group
    q = str(m.get("question") or "")
    if "draw" in q.lower():
        return "Draw"
    if q.startswith("Will ") and " win on " in q:
        return q[5:q.index(" win on ")].strip()
    return ""


def link_event(e: dict, registry: TeamRegistry, *, history: bool = False,
               ) -> tuple[list[LinkedMarket], str | None]:
    """The three result markets of one match event, or a reason they cannot be used.
    Team names must match the alias table exactly; nothing is guessed.

    history=True (D-024, closed events): markets without a `sportsMarketType` are accepted
    and other markets in the event are skipped rather than rejecting the event."""
    title = str(e.get("title") or "")
    if " vs. " not in title:
        return [], f"title not 'Home vs. Away': {_clip(title, 80)}"
    home_name, away_name = (x.strip() for x in title.split(" vs. ", 1))
    try:
        home = registry.resolve(PROVIDER, home_name)
        away = registry.resolve(PROVIDER, away_name)
    except UnknownTeamError as err:
        return [], f"unknown team name in {_clip(title, 80)}: {err}"
    out: dict[str, LinkedMarket] = {}
    for m in e.get("markets") or []:
        if not isinstance(m, dict):
            continue
        kind = m.get("sportsMarketType")
        if kind != "moneyline" and not (history and not kind):
            continue
        group = _group_of(m, history)
        outcome = ("home" if group == home_name else "away" if group == away_name
                   else "draw" if group.lower().startswith("draw") else None)
        outcomes, tokens = _list(m.get("outcomes")), token_ids(m)
        if outcome is None and history and not kind:
            continue  # an untyped side market in an old event
        if outcome is None or "Yes" not in outcomes or len(tokens) != len(outcomes):
            return [], f"unexpected market '{_clip(m.get('question'), 80)}' in {title}"
        prices = _list(m.get("outcomePrices"))
        try:
            settled = (float(prices[outcomes.index("Yes")])
                       if len(prices) == len(outcomes) else None)
        except (TypeError, ValueError):
            settled = None
        if outcome in out:
            return [], f"two '{outcome}' markets in {title}"
        out[outcome] = LinkedMarket(
            event_id=str(e.get("id")), event_slug=e.get("slug"), home_team_id=home,
            away_team_id=away, outcome=outcome, market_id=str(m.get("id")),
            condition_id=m.get("conditionId"), token_yes=str(tokens[outcomes.index("Yes")]),
            question=str(m.get("question") or ""), rules=str(m.get("description") or ""),
            game_start_utc=_parse_time(m.get("gameStartTime")) or _parse_time(
                e.get("startTime")),
            fee_schedule=m.get("feeSchedule") if isinstance(m.get("feeSchedule"), dict)
            else None,
            settled_yes=settled if history else None)
    if set(out) != {"home", "draw", "away"}:
        return [], f"expected home/draw/away markets in {title}, found {sorted(out)}"
    return [out["home"], out["draw"], out["away"]], None


def _price(level) -> float | None:
    try:
        p = float(level.get("price"))
    except (AttributeError, TypeError, ValueError):
        return None
    return p if 0 <= p <= 1 else None


def _size(level) -> float:
    try:
        return float(level.get("size"))
    except (AttributeError, TypeError, ValueError):
        return 0.0


def book_quote(book) -> dict:
    """Best prices and depth from a CLOB order book, whatever order the levels arrive in."""
    if not isinstance(book, dict):
        raise ProviderError(PROVIDER, "parse", "order book: expected an object")
    bids = [b for b in book.get("bids") or [] if _price(b) is not None]
    asks = [a for a in book.get("asks") or [] if _price(a) is not None]
    bb = max((_price(b) for b in bids), default=None)
    ba = min((_price(a) for a in asks), default=None)
    q = {"best_bid": bb, "best_ask": ba,
         "mid": round((bb + ba) / 2, 4) if bb is not None and ba is not None else None,
         "last_trade": _price({"price": book.get("last_trade_price")}),
         "bid_size": sum(_size(b) for b in bids if _price(b) == bb) if bb is not None else None,
         "ask_size": sum(_size(a) for a in asks if _price(a) == ba) if ba is not None else None,
         "bid_depth_2c": sum(_size(b) for b in bids if bb - _price(b) <= DEPTH_CENTS + 1e-9)
         if bb is not None else None,
         "ask_depth_2c": sum(_size(a) for a in asks if _price(a) - ba <= DEPTH_CENTS + 1e-9)
         if ba is not None else None,
         "book_hash": book.get("hash")}
    return q


def fetch_events(client: ProviderClient) -> tuple[Response, list[dict]]:
    """Open EPL events (one page holds a matchday's worth; more pages are followed)."""
    first = None
    out: list[dict] = []
    for page in range(MAX_PAGES):
        resp = client.get(f"{GAMMA}/events", params={
            "series_id": EPL_SERIES, "active": "true", "closed": "false", "limit": PAGE,
            "offset": page * PAGE})
        first = first or resp
        body = resp.json()
        items = body.get("data", body.get("events")) if isinstance(body, dict) else body
        if not isinstance(items, list):
            raise ProviderError(PROVIDER, "parse", "events: expected a list")
        out.extend(e for e in items if isinstance(e, dict))
        if len(items) < PAGE:
            break
    return first, out


# ---------------------------------------------------------------- past prices (D-024)

HISTORY_PROVIDER = "polymarket_history"  # its own daily request budget
# Fixed points before Polymarket's listed start: (name, seconds before the start).
HISTORY_POINTS = (("t24h", 86400), ("t3h", 10800), ("t1h", 3600), ("close", 60))
CLOSED_MAX_PAGES = 60  # up to 6,000 closed events (match and side events together)


def _items(body) -> list[dict]:
    items = body.get("events", body.get("data")) if isinstance(body, dict) else body
    if not isinstance(items, list):
        raise ProviderError(PROVIDER, "parse", "events: expected a list")
    return [e for e in items if isinstance(e, dict)]


def fetch_closed_events(client: ProviderClient, *, max_pages: int = CLOSED_MAX_PAGES,
                        log: Callable[[str], None] = print,
                        ) -> list[tuple[Response, list[dict]]]:
    """All closed EPL events, oldest first, one (response, events) pair per page.

    Uses Gamma's cursor ("keyset") listing, `/events/keyset` with `after_cursor` and
    `next_cursor`, because the plain `/events` listing refused a deep `offset` with HTTP
    422 (run 49255636782, 2026-12-14). If the cursor listing is refused, falls back to
    `/events` with `offset` and keeps whatever pages it read before a refusal."""
    params = {"series_id": EPL_SERIES, "closed": "true", "order": "startTime",
              "ascending": "true", "limit": PAGE}
    pages: list[tuple[Response, list[dict]]] = []
    seen: set = set()
    cursor = None
    try:
        for _ in range(max_pages):
            resp = client.get(f"{GAMMA}/events/keyset",
                              params={**params, **({"after_cursor": cursor} if cursor else {})})
            body = resp.json()
            items = [e for e in _items(body) if e.get("id") not in seen]
            seen |= {e.get("id") for e in items}
            pages.append((resp, items))
            cursor = body.get("next_cursor") if isinstance(body, dict) else None
            if not cursor or not items:
                return pages
        log(f"warning: stopped after {max_pages} pages of closed events")
        return pages
    except ProviderError as err:
        if err.kind not in ("http", "parse") or pages:
            raise
        log(f"cursor listing refused ({err}); using the offset listing instead")
    for page in range(max_pages):
        try:
            resp = client.get(f"{GAMMA}/events", params={**params, "offset": page * PAGE})
        except ProviderError as err:
            if err.kind != "http" or not pages:
                raise
            log(f"offset listing refused at offset {page * PAGE} ({err}); "
                f"continuing with the {len(pages)} pages read")
            break
        items = _items(resp.json())
        pages.append((resp, items))
        if len(items) < PAGE:
            break
    return pages


def price_before(body, as_of: datetime, start: datetime) -> tuple[dict | None, str | None]:
    """The usable point from a Data API v2 `/prices-history?as_of=` answer.

    Returns ({price, price_ts, resolution_seconds}, None) or (None, reason). A point is
    usable only if it is at or before `as_of` and its whole time bucket ended by the
    listed start, so no price from after kickoff (or the settled 1/0) can slip in."""
    pts = body.get("data") if isinstance(body, dict) else None
    if not isinstance(pts, list):
        raise ProviderError(PROVIDER, "parse", "prices-history: expected {'data': [...]}")
    best = None
    for p in pts:
        if not isinstance(p, dict):
            continue
        try:
            ts = datetime.fromtimestamp(int(p["timestamp"]), UTC)
            price = float(p["price"])
            res = int(p.get("resolution_seconds") or 0)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not 0 <= price <= 1 or ts > as_of:
            continue
        if best is None or ts > best["price_ts"]:
            best = {"price": price, "price_ts": ts, "resolution_seconds": res}
    if best is None:
        return None, "no price at or before this time"
    end = best["price_ts"].timestamp() + best["resolution_seconds"]
    if best["price_ts"] >= start or end > start.timestamp():
        return None, "only point's time bucket reaches past the start"
    return best, None

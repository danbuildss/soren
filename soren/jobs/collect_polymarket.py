"""Collect Polymarket match prices before kickoff (D-023). Read-only, append-only.

Each run (every 15 minutes, started by cron-job.org):
  1. If no stored match kicks off within the next ~25 hours, stop: no request is made.
  2. Read Polymarket's open EPL events (one request), link each match event's home /
     draw / away markets to the stored fixture by exact team names, and store each
     market once with its resolution text.
  3. For each match inside a snapshot window (about 24 h, 3 h, 1 h and the last 20
     minutes before kickoff), read the order book of each outcome once and store best
     bid / ask, depth and last trade.

Kickoff time comes from Soren's fixture (FPL). Polymarket's own start time is stored and
a disagreement is reported. Nothing here places orders or uses any account.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from soren.config import Competition
from soren.db import repository as repo
from soren.http import ProviderClient
from soren.identity import TeamRegistry
from soren.providers import polymarket as pm

KICKOFF_MISMATCH = timedelta(minutes=10)


def _upcoming(conn, competition: str, now: datetime) -> list[dict]:
    return conn.execute(
        """select id, home_team_id, away_team_id, kickoff_utc from soren.fixtures
           where competition_code=%s and status='scheduled' and kickoff_utc > %s
             and kickoff_utc <= %s order by kickoff_utc""",
        (competition, now, now + timedelta(minutes=pm.LOOKAHEAD_MINUTES))).fetchall()


def collect(conn: psycopg.Connection, client: ProviderClient, comp: Competition,
            registry: TeamRegistry, *, now: datetime | None = None,
            summary: dict | None = None, log: Callable[[str], None] = print) -> dict:
    summary = summary if summary is not None else {}
    now = now or datetime.now(UTC)
    upcoming = _upcoming(conn, comp.code, now)
    summary.update(upcoming=len(upcoming), linked=0, unlinked=[], new_markets=0, quotes=0)
    if not upcoming:
        log("no match kicks off in the next 25 hours; no request made")
        return summary
    by_teams = {(f["home_team_id"], f["away_team_id"]): f for f in upcoming}

    resp, events = pm.fetch_events(client)
    match_events = [e for e in events if pm.is_match_event(e)]
    payload = [{k: e.get(k) for k in ("id", "slug", "title", "startTime", "markets")}
               for e in match_events]
    with conn.transaction():
        snap = repo.store_snapshot(conn, pm.PROVIDER, f"events:{pm.EPL_SERIES}", resp,
                                   {"events": payload})
        linked: dict[int, list[dict]] = {}
        for e in match_events:
            markets, why = pm.link_event(e, registry)
            if why:
                summary["unlinked"].append(why)
                continue
            fx = by_teams.get((markets[0].home_team_id, markets[0].away_team_id))
            if fx is None:
                continue  # not within the next 25 hours (or not a stored fixture yet)
            gs = markets[0].game_start_utc
            if gs and abs(gs - fx["kickoff_utc"]) > KICKOFF_MISMATCH:
                log(f"kickoff differs: {e.get('title')} Soren {fx['kickoff_utc']:%d %b %H:%M}"
                    f" UTC, Polymarket {gs:%d %b %H:%M} UTC; Soren's time is used")
            rows = []
            for m in markets:
                row = conn.execute(
                    """insert into soren.polymarket_markets
                         (fixture_id, outcome, market_id, condition_id, token_yes, event_id,
                          event_slug, question, rules, rules_sha256, game_start_utc,
                          fee_schedule, snapshot_id)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       on conflict (market_id) do nothing returning id""",
                    (fx["id"], m.outcome, m.market_id, m.condition_id, m.token_yes,
                     m.event_id, m.event_slug, m.question, m.rules,
                     hashlib.sha256(m.rules.encode()).hexdigest(), m.game_start_utc,
                     Jsonb(m.fee_schedule) if m.fee_schedule else None, snap)).fetchone()
                summary["new_markets"] += 1 if row else 0
                rows.append(conn.execute(
                    """select id, outcome, token_yes, fixture_id from soren.polymarket_markets
                       where market_id=%s""", (m.market_id,)).fetchone())
            if any(r["fixture_id"] != fx["id"] for r in rows):
                summary["unlinked"].append(f"{e.get('title')}: market already linked to "
                                           "another fixture")
                continue
            linked[fx["id"]] = rows
            summary["linked"] += 1

    missing = [f for f in upcoming if f["id"] not in linked]
    if missing:
        names = ", ".join(f"{registry.name(f['home_team_id'])} v "
                          f"{registry.name(f['away_team_id'])}" for f in missing)
        log(f"{len(missing)} upcoming match(es) without a Polymarket market yet: {names}")
    summary["no_market_yet"] = len(missing)

    for f in upcoming:
        rows = linked.get(f["id"])
        if not rows:
            continue
        minutes = (f["kickoff_utc"] - now).total_seconds() / 60
        window = pm.window_for(minutes)
        if window is None:
            continue
        done = {r["market_ref"] for r in conn.execute(
            """select market_ref from soren.polymarket_quotes
               where fixture_id=%s and window_name=%s""", (f["id"], window)).fetchall()}
        for r in rows:
            if r["id"] in done:
                continue
            book_resp = client.get(f"{pm.CLOB}/book", params={"token_id": r["token_yes"]})
            q = pm.book_quote(book_resp.json())
            with conn.transaction():
                bsnap = repo.store_snapshot(conn, pm.PROVIDER, f"book:{r['token_yes']}",
                                            book_resp, book_resp.json())
                conn.execute(
                    """insert into soren.polymarket_quotes
                         (market_ref, fixture_id, window_name, seen_at, minutes_to_kickoff,
                          best_bid, best_ask, mid, last_trade, bid_size, ask_size,
                          bid_depth_2c, ask_depth_2c, book_hash, snapshot_id)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       on conflict (market_ref, window_name) do nothing""",
                    (r["id"], f["id"], window, book_resp.retrieved_at, round(minutes, 1),
                     q["best_bid"], q["best_ask"], q["mid"], q["last_trade"], q["bid_size"],
                     q["ask_size"], q["bid_depth_2c"], q["ask_depth_2c"], q["book_hash"],
                     bsnap))
            summary["quotes"] += 1
        log(f"{registry.name(f['home_team_id'])} v {registry.name(f['away_team_id'])}: "
            f"window {window} ({minutes:.0f} min to kickoff)")

    log(f"polymarket: {summary['upcoming']} upcoming, {summary['linked']} linked, "
        f"{summary['new_markets']} new markets, {summary['quotes']} prices stored; "
        f"unlinked: {summary['unlinked'] or 'none'}")
    return summary

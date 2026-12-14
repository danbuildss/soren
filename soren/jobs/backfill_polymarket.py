"""Read back Polymarket's past EPL match prices (D-024). Read-only, append-only, resumable.

1. Page through every closed EPL event on Polymarket (Gamma API, oldest first).
2. For each single-match event, link its home / draw / away markets to a stored fixture
   by exact team names. The fixture must have finished, Polymarket's listed start must be
   within 15 minutes of Soren's kickoff, and Polymarket's settlement must agree with the
   stored result. Anything else is reported and skipped (postponed, abandoned, voided,
   unknown team name): nothing is guessed.
3. For each linked market, ask the Data API v2 for the price at 24 h, 3 h and 1 h before
   the listed start and 60 seconds before it, and store the point returned, or NULL with
   the reason when no point before the start exists.

Points already stored are not asked for again, so a run that stops (time limit, request
budget) is continued by simply running it again.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from datetime import timedelta

import psycopg
from psycopg.types.json import Jsonb

from soren.config import Competition
from soren.db import repository as repo
from soren.errors import ProviderError, UnknownTeamError
from soren.http import ProviderClient
from soren.identity import TeamRegistry
from soren.providers import polymarket as pm

KICKOFF_TOLERANCE = timedelta(minutes=15)
MAX_ERRORS = 25  # refused price requests before the run stops


def _fixture(conn, comp: str, home: str, away: str, start) -> dict | None:
    return conn.execute(
        """select id, status, kickoff_utc, kickoff_date, home_goals, away_goals
           from soren.fixtures
           where competition_code=%s and home_team_id=%s and away_team_id=%s
             and kickoff_date between (%s::timestamptz at time zone 'UTC')::date - 1
                                  and (%s::timestamptz at time zone 'UTC')::date + 1""",
        (comp, home, away, start, start)).fetchone()


def _settlement_agrees(markets: list[pm.LinkedMarket], fx: dict) -> bool:
    won = ("home" if fx["home_goals"] > fx["away_goals"]
           else "away" if fx["home_goals"] < fx["away_goals"] else "draw")
    return all(m.settled_yes is not None and round(m.settled_yes) == (m.outcome == won)
               for m in markets)


def _store_markets(conn, fx_id: int, markets: list[pm.LinkedMarket], snap: int) -> list[dict]:
    rows = []
    for m in markets:
        conn.execute(
            """insert into soren.polymarket_markets
                 (fixture_id, outcome, market_id, condition_id, token_yes, event_id,
                  event_slug, question, rules, rules_sha256, game_start_utc,
                  fee_schedule, snapshot_id)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (market_id) do nothing""",
            (fx_id, m.outcome, m.market_id, m.condition_id, m.token_yes, m.event_id,
             m.event_slug, m.question, m.rules, hashlib.sha256(m.rules.encode()).hexdigest(),
             m.game_start_utc, Jsonb(m.fee_schedule) if m.fee_schedule else None, snap))
        rows.append(conn.execute(
            """select id, outcome, token_yes, fixture_id from soren.polymarket_markets
               where market_id=%s""", (m.market_id,)).fetchone())
    return rows


def backfill(conn: psycopg.Connection, client: ProviderClient, comp: Competition,
             registry: TeamRegistry, *, max_matches: int | None = None,
             max_minutes: float | None = None, clock: Callable[[], float] = time.monotonic,
             summary: dict | None = None, log: Callable[[str], None] = print) -> dict:
    """max_minutes: stop cleanly between matches after this long (run 49259988987 was cut
    off by the workflow's 45-minute step limit and printed nothing)."""
    deadline = clock() + max_minutes * 60 if max_minutes else None
    summary = summary if summary is not None else {}
    summary.update(closed_events=0, match_events=0, linked=0, skipped={}, unknown_names=[],
                   points_stored=0, points_without_price=0, matches_done=0,
                   errors=0)

    def skip(kind: str, detail: str) -> None:
        summary["skipped"].setdefault(kind, []).append(detail)

    pages = pm.fetch_closed_events(client, log=log)
    work: list[tuple[dict, list[dict], object]] = []
    for page_no, (resp, events) in enumerate(pages):
        summary["closed_events"] += len(events)
        matches = [e for e in events if pm.is_match_event(e)]
        summary["match_events"] += len(matches)
        payload = [{k: e.get(k) for k in ("id", "slug", "title", "startTime", "markets")}
                   for e in matches]
        with conn.transaction():
            snap = repo.store_snapshot(conn, pm.PROVIDER,
                                       f"events-closed:{pm.EPL_SERIES}:page{page_no}", resp,
                                       {"events": payload})
            for e in matches:
                title = str(e.get("title") or "")
                markets, why = pm.link_event(e, registry, history=True)
                if why:
                    if why.startswith("unknown team name"):
                        summary["unknown_names"].append(title)
                    skip("not linkable", why)
                    continue
                start = markets[0].game_start_utc
                if start is None:
                    skip("no start time", title)
                    continue
                fx = _fixture(conn, comp.code, markets[0].home_team_id,
                              markets[0].away_team_id, start)
                if fx is None:
                    skip("no stored fixture near that date", f"{title} ({start:%Y-%m-%d})")
                    continue
                if fx["status"] != "finished":
                    skip("fixture not finished", f"{title} ({start:%Y-%m-%d}, {fx['status']})")
                    continue
                if fx["kickoff_utc"] and abs(fx["kickoff_utc"] - start) > KICKOFF_TOLERANCE:
                    skip("kickoff differs by more than 15 minutes",
                         f"{title}: Soren {fx['kickoff_utc']:%Y-%m-%d %H:%M}, "
                         f"Polymarket {start:%Y-%m-%d %H:%M} UTC")
                    continue
                if not _settlement_agrees(markets, fx):
                    skip("settlement disagrees with the stored result",
                         f"{title} ({start:%Y-%m-%d})")
                    continue
                rows = _store_markets(conn, fx["id"], markets, snap)
                if any(r["fixture_id"] != fx["id"] for r in rows):
                    skip("market already linked to another fixture", title)
                    continue
                summary["linked"] += 1
                work.append((fx, rows, start))

    try:
        _report_links(summary, registry, work, log)
        _read_prices(conn, client, work, max_matches, summary, log, deadline, clock)
    except ProviderError as err:
        if err.kind != "budget_exhausted":
            raise
        log(f"request budget reached: {err}; run again tomorrow to continue")
    _report(summary, log)
    return summary


def _read_prices(conn, client, work, max_matches, summary, log, deadline=None,
                 clock=time.monotonic) -> None:
    for n, (fx, rows, start) in enumerate(work, 1):
        if deadline is not None and clock() >= deadline:
            log(f"time limit reached after {summary['matches_done']} matches read this run; "
                "run again to continue")
            break
        if n % 25 == 0:
            log(f"... {n}/{len(work)} linked matches checked, {summary['points_stored']} "
                "prices stored so far")
        if max_matches is not None and summary["matches_done"] >= max_matches:
            log(f"stopped after {max_matches} matches (--max-matches); run again to continue")
            break
        have = {(r["market_ref"], r["point_name"]) for r in conn.execute(
            "select market_ref, point_name from soren.polymarket_history where fixture_id=%s",
            (fx["id"],)).fetchall()}
        asked = False
        for r in rows:
            for name, seconds in pm.HISTORY_POINTS:
                if (r["id"], name) in have:
                    continue
                as_of = start - timedelta(seconds=seconds)
                try:
                    resp = client.get(f"{pm.DATA_API}/v2/prices-history", params={
                        "token_id": r["token_yes"], "as_of": int(as_of.timestamp())})
                    point, note = pm.price_before(resp.json(), as_of, start)
                except ProviderError as err:
                    if err.kind == "budget_exhausted":
                        raise
                    # Not stored, so the next run asks again.
                    summary["errors"] += 1
                    log(f"fixture {fx['id']} {r['outcome']} {name}: {err}")
                    if summary["errors"] >= MAX_ERRORS:
                        raise
                    continue
                asked = True
                with conn.transaction():
                    snap = repo.store_snapshot(conn, pm.PROVIDER,
                                               f"prices-history:{r['token_yes']}:{name}",
                                               resp, resp.json())
                    conn.execute(
                        """insert into soren.polymarket_history
                             (market_ref, fixture_id, point_name, game_start_utc, as_of,
                              price_ts, price, resolution_seconds, note, snapshot_id)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                           on conflict (market_ref, point_name) do nothing""",
                        (r["id"], fx["id"], name, start, as_of,
                         point and point["price_ts"], point and point["price"],
                         point and point["resolution_seconds"], note, snap))
                summary["points_stored"] += 1
                summary["points_without_price"] += point is None
        summary["matches_done"] += asked


def _report_links(summary: dict, registry: TeamRegistry, work: list,
                  log: Callable[[str], None]) -> None:
    """Printed before prices are read, so it survives a run that is cut off."""
    log(f"closed events: {summary['closed_events']}, single matches: "
        f"{summary['match_events']}, linked: {summary['linked']}")
    for kind, items in summary["skipped"].items():
        log(f"skipped ({kind}): {len(items)}")
        for item in items[:40]:
            log(f"  - {item}")
    names = sorted({n.strip() for t in summary["unknown_names"] for n in t.split(" vs. ")
                    if _unknown(registry, n)})
    summary["unknown_name_list"] = names
    if names:
        log("team names not in the alias table (add to config/teams, never guess): "
            + "; ".join(names))


def _report(summary: dict, log: Callable[[str], None]) -> None:
    log(f"polymarket history: {summary['closed_events']} closed events, "
        f"{summary['match_events']} single matches, {summary['linked']} linked, "
        f"{summary['points_stored']} prices stored this run "
        f"({summary['points_without_price']} without a usable price), "
        f"{summary['matches_done']} matches read, {summary['errors']} refused requests")


def _unknown(registry: TeamRegistry, name: str) -> bool:
    try:
        registry.resolve(pm.PROVIDER, name.strip())
    except UnknownTeamError:
        return True
    return False

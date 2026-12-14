"""D-024: reading back Polymarket's past EPL prices, against a fake API (no network)."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import numpy as np
import pandas as pd
import pytest

from soren.http import Budget, ProviderClient
from soren.providers import polymarket as pm

KO = datetime(2025, 8, 15, 19, 0, tzinfo=UTC)


def ts(dt: datetime) -> int:
    return int(dt.timestamp())


# ---------------------------------------------------------------- price_before


def test_price_before_takes_last_point_whose_bucket_ended_before_start():
    as_of = KO - timedelta(hours=3)
    body = {"data": [{"timestamp": ts(KO - timedelta(hours=9)), "price": 0.70,
                      "resolution_seconds": 10800},
                     {"timestamp": ts(KO - timedelta(hours=6)), "price": 0.75,
                      "resolution_seconds": 10800},
                     {"timestamp": ts(KO - timedelta(hours=2)), "price": 0.99}]}  # after as_of
    p, why = pm.price_before(body, as_of, KO)
    assert why is None and p["price"] == 0.75 and p["price_ts"] == KO - timedelta(hours=6)


def test_price_before_never_uses_a_price_from_after_kickoff():
    as_of = KO - timedelta(seconds=60)
    # a 3-hour bucket starting 1 hour before kickoff also covers the first two hours of play
    crossing = {"data": [{"timestamp": ts(KO - timedelta(hours=1)), "price": 1.0,
                          "resolution_seconds": 10800}]}
    assert pm.price_before(crossing, as_of, KO) == (
        None, "only point's time bucket reaches past the start")
    assert pm.price_before({"data": []}, as_of, KO)[0] is None
    assert pm.price_before({"data": [{"timestamp": ts(KO), "price": 0.5}]}, KO, KO)[0] is None
    with pytest.raises(Exception, match="parse"):
        pm.price_before([], as_of, KO)


# ---------------------------------------------------------------- linking old events


def old_mkt(mid, question, yes_price, kind=None, group=None, start="2025-08-15T19:00:00Z"):
    m = {"id": mid, "conditionId": f"c{mid}", "question": question, "closed": True,
         "outcomes": '["Yes", "No"]', "outcomePrices": json.dumps([yes_price, "0"]),
         "clobTokenIds": json.dumps([f"y{mid}", f"n{mid}"]), "description": "rules",
         "gameStartTime": start}
    if kind:
        m["sportsMarketType"] = kind
    if group:
        m["groupItemTitle"] = group
    return m


def event(eid, home, away, start, results, extra=()):
    """results: Yes settlement for home, draw, away."""
    h, d, a = results
    day = start[:10]
    return {"id": eid, "slug": f"epl-{eid}", "title": f"{home} vs. {away}", "startTime": start,
            "markets": [old_mkt(f"{eid}h", f"Will {home} win on {day}?", h, start=start),
                        old_mkt(f"{eid}d", f"Will {home} vs. {away} end in a draw?", d,
                                start=start),
                        old_mkt(f"{eid}a", f"Will {away} win on {day}?", a, start=start),
                        *extra]}


LIV_BOU = event("1", "Liverpool", "Bournemouth", "2025-08-15T19:00:00Z", ("1", "0", "0"),
                extra=[old_mkt("1x", "Will both teams score?", "1")])


def test_old_events_link_without_market_type_or_group(registry):
    ms, why = pm.link_event(LIV_BOU, registry, history=True)
    assert why is None
    assert [(m.outcome, m.token_yes, m.settled_yes) for m in ms] == [
        ("home", "y1h", 1.0), ("draw", "y1d", 0.0), ("away", "y1a", 0.0)]
    assert ms[0].home_team_id == "liverpool" and ms[0].away_team_id == "afc-bournemouth"
    # the live collector stays strict: untyped markets are not result markets there
    assert "expected home/draw/away" in pm.link_event(LIV_BOU, registry)[1]


# ---------------------------------------------------------------- backfill job


class World:
    def __init__(self, c):
        from soren.config import get_competition

        self.c, self.comp = c, get_competition("en.1")
        c.execute("insert into soren.competitions values ('en.1','EPL','England','league',"
                  "'Europe/London',true)")
        sid = c.execute("insert into soren.seasons (competition_code,label) "
                        "values ('en.1','2025-26') returning id").fetchone()["id"]
        for t in ("liverpool", "afc-bournemouth", "aston-villa", "newcastle-united",
                  "brighton-hove-albion", "fulham", "arsenal"):
            c.execute("insert into soren.teams (id,name) values (%s,%s)", (t, t))

        def fx(h, a, ko, hg, ag, status="finished"):
            return c.execute(
                "insert into soren.fixtures (competition_code,season_id,home_team_id,"
                "away_team_id,kickoff_date,kickoff_utc,status,home_goals,away_goals) values "
                "('en.1',%s,%s,%s,%s,%s,%s,%s,%s) returning id",
                (sid, h, a, ko.date(), ko, status, hg, ag)).fetchone()["id"]

        self.liv = fx("liverpool", "afc-bournemouth", KO, 4, 2)
        # Polymarket says Newcastle won; Soren's stored result is a draw: not used.
        fx("aston-villa", "newcastle-united", KO + timedelta(hours=16, minutes=30), 0, 0)
        self.requests: list[httpx.Request] = []
        self.events = [
            LIV_BOU,
            {"id": "s", "title": "Liverpool vs. Bournemouth - More Markets", "markets": []},
            event("2", "Aston Villa", "Newcastle", "2025-08-16T11:30:00Z", ("0", "0", "1")),
            event("3", "Brighton", "Fulham", "2025-08-16T14:00:00Z", ("0", "1", "0")),
            event("4", "Wrexham", "Arsenal", "2025-08-16T14:00:00Z", ("0", "1", "0")),
        ]

    def client(self, budget=100):
        def h(req):
            self.requests.append(req)
            if req.url.path == "/events/keyset":
                assert req.url.params["closed"] == "true" and "offset" not in req.url.params
                # two pages joined by a cursor, like Gamma's keyset listing
                if req.url.params.get("after_cursor") == "c2":
                    return httpx.Response(200, json={"events": self.events[3:]})
                return httpx.Response(200, json={"events": self.events[:3],
                                                 "next_cursor": "c2"})
            if req.url.path == "/events":
                assert req.url.params["closed"] == "true"
                return httpx.Response(200, json=self.events)
            if req.url.path == "/v2/prices-history":
                as_of = int(req.url.params["as_of"])
                # 3-hour points starting 30 minutes before the time asked for
                return httpx.Response(200, json={"data": [
                    {"timestamp": as_of - 1800, "price": 0.70, "resolution_seconds": 10800}]})
            return httpx.Response(404)
        return ProviderClient(pm.HISTORY_PROVIDER, Budget(pm.HISTORY_PROVIDER, budget),
                              transport=httpx.MockTransport(h))


def test_backfill_links_checks_and_stores_prices_once(aconn, registry):
    from soren.jobs.backfill_polymarket import backfill

    w = World(aconn)
    lines: list[str] = []
    s = backfill(aconn, w.client(), w.comp, registry, log=lines.append)
    assert s["match_events"] == 4 and s["linked"] == 1
    assert s["unknown_name_list"] == ["Arsenal", "Wrexham"]  # short names not yet seen
    assert "settlement disagrees with the stored result" in s["skipped"]
    assert "no stored fixture near that date" in s["skipped"]  # Brighton v Fulham
    assert s["points_stored"] == 12
    rows = aconn.execute(
        "select m.outcome, h.point_name, h.price, h.note from soren.polymarket_history h "
        "join soren.polymarket_markets m on m.id=h.market_ref order by 1, 2").fetchall()
    assert len(rows) == 12
    by_point = {(r["outcome"], r["point_name"]): r for r in rows}
    # 24 h and 3 h: the 3-hour bucket ends before kickoff. 1 h and last: it would reach
    # past kickoff, so no price is stored (NULL with the reason), never a later one.
    assert float(by_point[("home", "t24h")]["price"]) == 0.70
    assert float(by_point[("home", "t3h")]["price"]) == 0.70
    assert by_point[("home", "t1h")]["price"] is None
    assert by_point[("home", "close")]["note"].startswith("only point's time bucket")
    assert all(r.method == "GET" for r in w.requests)  # read-only

    # Run again: only the event list is read; no price is asked for twice.
    w.requests.clear()
    s2 = backfill(aconn, w.client(), w.comp, registry, log=lambda _: None)
    assert s2["points_stored"] == 0 and {r.url.path for r in w.requests} == {"/events/keyset"}
    with pytest.raises(Exception, match="append-only|not allowed|forbid"):
        aconn.execute("update soren.polymarket_history set price=0.5")


def test_backfill_stops_cleanly_at_the_request_budget(aconn, registry):
    from soren.jobs.backfill_polymarket import backfill

    w = World(aconn)
    lines: list[str] = []
    s = backfill(aconn, w.client(budget=6), w.comp, registry, log=lines.append)
    assert s["points_stored"] == 4  # 2 event pages + 4 prices
    assert any("budget reached" in x for x in lines)
    s2 = backfill(aconn, w.client(), w.comp, registry, log=lambda _: None)
    assert s2["points_stored"] == 8  # carries on where it stopped


def test_history_workflow_trigger_is_allowed():
    import re
    from pathlib import Path

    root = Path(__file__).parents[1]
    sql = (root / "migrations/0001_foundation.sql").read_text()
    allowed = set(re.findall(r"'(\w+)'", re.search(r"trigger in \(([^)]*)\)", sql).group(1)))
    used = re.findall(r"--trigger (\w+)",
                      (root / ".github/workflows/polymarket-history.yml").read_text())
    assert used and set(used) <= allowed


# ---------------------------------------------------------------- report


def synthetic(n=40, seed=1):
    rng = np.random.default_rng(seed)
    hist, bk = [], []
    for i in range(n):
        start = datetime(2025, 9, 1, 15, tzinfo=UTC) + timedelta(days=i)
        p = rng.dirichlet([5, 3, 4])
        hg, ag = [(2, 0), (1, 1), (0, 1)][rng.choice(3, p=p)]
        bk.append({"fixture_id": i, "source": "pinnacle_closing" if i % 2 else
                   "average_closing", "p_home": p[0], "p_draw": p[1], "p_away": p[2]})
        for point, secs in pm.HISTORY_POINTS:
            noise = 0.06 if point == "t24h" else 0.01
            q = np.clip(p + rng.normal(0, noise, 3), 0.02, 0.98) * 1.02
            for o, v in zip(("home", "draw", "away"), q, strict=True):
                hist.append({"fixture_id": i, "season": "2025-26", "point_name": point,
                             "outcome": o, "price": float(v),
                             "price_ts": start - timedelta(seconds=secs + 600),
                             "game_start_utc": start, "home_goals": hg, "away_goals": ag,
                             "home_name": "A", "away_name": "B"})
    return pd.DataFrame(hist), pd.DataFrame(bk)


def test_report_compares_with_bookmaker_and_measures_movement():
    from soren.evaluation import polymarket as ev

    hist, bk = synthetic()
    rows = {r["point"]: r for r in ev.compare(hist, bk)}
    assert rows["close"]["matches"] == 40 and rows["close"]["paired"] == 40
    assert rows["close"]["raw_sum"] > 1  # Polymarket's prices add up to more than 1
    assert rows["close"]["pinnacle"] == 20
    assert rows["close"]["gap_mean"] < rows["t24h"]["gap_mean"]
    mv = ev.movement(hist, bk)
    assert mv["matches"] == 40 and mv["towards"] > 0.5
    md = ev.render(hist, bk, "en.1", now=datetime(2026, 12, 13, tzinfo=UTC))
    assert "As of 2026-12-13 00:00 UTC" in md and "move towards the bookmaker" in md
    assert "Largest gaps" in md


def test_report_needs_all_three_prices_and_says_when_empty():
    from soren.evaluation import polymarket as ev

    hist, bk = synthetic(n=12)
    hist.loc[(hist.fixture_id == 0) & (hist.outcome == "draw"), "price"] = np.nan
    assert ev.compare(hist, bk)[0]["matches"] == 11
    assert "No Polymarket past prices stored yet" in ev.render(pd.DataFrame(), bk, "en.1")


def test_report_loads_from_the_database(aconn, registry):
    from soren.evaluation import polymarket as ev
    from soren.jobs.backfill_polymarket import backfill

    w = World(aconn)
    backfill(aconn, w.client(), w.comp, registry, log=lambda _: None)
    hist, bk = ev.load(aconn, "en.1")
    assert len(hist) == 12 and bk.empty
    md = ev.render(hist, bk, "en.1")
    assert "1 matches with Polymarket markets (2025-26)" in md


def test_closed_events_fall_back_to_offset_and_keep_pages_before_a_refusal():
    """Run 49255636782: /events refused a deep offset with HTTP 422."""
    seen = []

    def h(req):
        seen.append(req.url.path)
        if req.url.path == "/events/keyset":
            return httpx.Response(404)
        if int(req.url.params["offset"]) >= 2 * pm.PAGE:
            return httpx.Response(422, json={"error": "offset too large"})
        return httpx.Response(200, json=[{"id": f"{req.url.params['offset']}-{i}"}
                                         for i in range(pm.PAGE)])

    lines = []
    client = ProviderClient(pm.HISTORY_PROVIDER, Budget(pm.HISTORY_PROVIDER, 20),
                            transport=httpx.MockTransport(h), max_attempts=1)
    pages = pm.fetch_closed_events(client, log=lines.append)
    assert len(pages) == 2 and sum(len(e) for _, e in pages) == 2 * pm.PAGE
    assert any("offset listing refused at offset 200" in x for x in lines)
    assert seen[0] == "/events/keyset"


def test_backfill_reports_links_first_and_stops_cleanly_at_the_time_limit(aconn, registry):
    """Run 49259988987 was cut off by the step limit and printed nothing."""
    from soren.jobs.backfill_polymarket import backfill

    w = World(aconn)
    ticks = iter([0.0, 10_000.0])
    lines: list[str] = []
    s = backfill(aconn, w.client(), w.comp, registry, max_minutes=1,
                 clock=lambda: next(ticks, 10_000.0), log=lines.append)
    assert s["points_stored"] == 0 and s["linked"] == 1
    first = next(i for i, x in enumerate(lines) if x.startswith("closed events:"))
    stop = next(i for i, x in enumerate(lines) if x.startswith("time limit reached"))
    names = next(i for i, x in enumerate(lines) if x.startswith("team names not in"))
    assert first < names < stop

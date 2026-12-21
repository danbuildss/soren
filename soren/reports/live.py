"""Live report: upcoming forecasts and the scorecard of resolved live forecasts."""

from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

FAMILY_LABEL = {"league-frequency": "Baseline", "elo": "Elo", "dixon-coles": "Dixon-Coles"}
ORDER = ["league-frequency", "elo", "dixon-coles"]
SOURCES = {"fpl": "FPL", "football_data_uk": "football-data.co.uk",
           "openfootball": "OpenFootball"}


def _pct(x) -> str:
    return "—" if x is None else f"{x * 100:.0f}%"


REGULAR_SHARE = 0.45   # "regular": played at least 45% of the team's league minutes


def gather(conn, competition: str, now: datetime | None = None) -> dict:
    now = now or conn.execute("select now() as t").fetchone()["t"]
    upcoming = conn.execute(
        """select f.id, f.kickoff_utc, th.name as home, ta.name as away, mv.family,
                  f.home_team_id, f.away_team_id, f.season_id,
                  (select max(p.kickoff_utc) from soren.fixtures p
                    where p.competition_code=f.competition_code and p.status='finished'
                      and f.home_team_id in (p.home_team_id, p.away_team_id)
                      and p.kickoff_utc < f.kickoff_utc
                      and p.kickoff_utc > f.kickoff_utc - interval '30 days') as home_last,
                  (select max(p.kickoff_utc) from soren.fixtures p
                    where p.competition_code=f.competition_code and p.status='finished'
                      and f.away_team_id in (p.home_team_id, p.away_team_id)
                      and p.kickoff_utc < f.kickoff_utc
                      and p.kickoff_utc > f.kickoff_utc - interval '30 days') as away_last,
                  fc.model_version_id, fc.revision, fc.generated_at, fc.abstained,
                  fc.abstain_reason, fc.p_home, fc.p_draw, fc.p_away, fc.markets
           from soren.fixtures f
           join soren.teams th on th.id=f.home_team_id
           join soren.teams ta on ta.id=f.away_team_id
           join lateral (select distinct on (model_version_id) * from soren.forecasts
                         where fixture_id=f.id and kind='live'
                         order by model_version_id, revision desc) fc on true
           join soren.model_versions mv on mv.id=fc.model_version_id
           where f.competition_code=%s and f.status='scheduled' and f.kickoff_utc > %s
           order by f.kickoff_utc, f.id""", (competition, now)).fetchall()
    score = conn.execute(
        """select mv.family, fc.model_version_id, count(*) as n, avg(e.rps) as rps,
                  avg(e.brier) as brier, avg(e.log_loss) as log_loss
           from soren.evaluations e
           join soren.forecasts fc on fc.id=e.forecast_id
           join soren.model_versions mv on mv.id=fc.model_version_id
           join soren.resolutions r on r.id=e.resolution_id
           join soren.fixtures f on f.id=r.fixture_id
           where f.competition_code=%s and fc.kind='live'
             and not exists (select 1 from soren.resolutions r2 where r2.supersedes_id=r.id)
           group by 1, 2""", (competition,)).fetchall()
    # Agreement is read from every provider's latest observation now, so a second source
    # that arrives days after the match still counts (resolutions themselves are fixed).
    sources = conn.execute(
        """with latest as (
             select distinct on (o.fixture_id, o.provider) o.fixture_id, o.provider,
                    o.home_goals, o.away_goals
             from soren.fixture_observations o
             where o.status='finished'
             order by o.fixture_id, o.provider, o.observed_at desc, o.id desc)
           select r.fixture_id, count(distinct l.provider) as k,
                  array_agg(distinct l.provider order by l.provider) as providers
           from soren.resolutions r join soren.fixtures f on f.id=r.fixture_id
           left join latest l on l.fixture_id=r.fixture_id
                and (l.home_goals, l.away_goals) = (r.home_goals, r.away_goals)
           where f.competition_code=%s
             and not exists (select 1 from soren.resolutions r2 where r2.supersedes_id=r.id)
           group by r.fixture_id""", (competition,)).fetchall()
    recent = conn.execute(
        """select f.id, f.kickoff_utc, th.name as home, ta.name as away, r.home_goals,
                  r.away_goals, r.outcome, r.verified_by, r.resolved_at, mv.family,
                  fc.abstained, fc.p_home, fc.p_draw, fc.p_away,
                  case r.outcome when 'home' then fc.p_home when 'draw' then fc.p_draw
                                 else fc.p_away end as p_actual
           from soren.resolutions r
           join soren.fixtures f on f.id=r.fixture_id
           join soren.teams th on th.id=f.home_team_id
           join soren.teams ta on ta.id=f.away_team_id
           join lateral (select distinct on (model_version_id) * from soren.forecasts
                         where fixture_id=f.id and kind='live'
                         order by model_version_id, revision desc) fc on true
           join soren.model_versions mv on mv.id=fc.model_version_id
           where f.competition_code=%s
             and not exists (select 1 from soren.resolutions r2 where r2.supersedes_id=r.id)
           order by f.kickoff_utc desc, f.id""", (competition,)).fetchall()
    synced = conn.execute(
        """select max(last_retrieved_at) as at from soren.source_snapshots
           where provider='fpl' and resource like %s""",
        (f"fixtures:{competition}:%",)).fetchone()["at"]
    # Latest Polymarket price per match and outcome (D-023, D-025; 8 days for /week):
    # shown next to Soren's view as a measurement only. Mid of best bid and ask, else the
    # last trade.
    pm_rows = conn.execute(
        """select distinct on (q.fixture_id, m.outcome) q.fixture_id, m.outcome,
                  coalesce(q.mid, q.last_trade) as price, q.seen_at
           from soren.polymarket_quotes q
           join soren.polymarket_markets m on m.id=q.market_ref
           join soren.fixtures f on f.id=q.fixture_id
           where f.competition_code=%s and f.kickoff_utc > %s - interval '8 days'
           order by q.fixture_id, m.outcome, q.seen_at desc""", (competition, now)).fetchall()
    polymarket: dict[int, dict] = {}
    for r in pm_rows:
        if r["price"] is None:
            continue
        e = polymarket.setdefault(r["fixture_id"], {"seen_at": r["seen_at"]})
        e[r["outcome"]] = float(r["price"])
        e["seen_at"] = min(e["seen_at"], r["seen_at"])
    polymarket = {k: v for k, v in polymarket.items()
                  if all(o in v for o in ("home", "draw", "away"))}
    # Team news (D-029): regular players (at least REGULAR_SHARE of their team's league
    # minutes) whose latest FPL status is doubtful, injured or suspended. Information
    # only; the news text is third-party and untrusted (escaped wherever shown).
    team_ids = {t for r in upcoming for t in (r["home_team_id"], r["away_team_id"])}
    seasons = {r["season_id"] for r in upcoming}
    news: dict[str, list[dict]] = {}
    # Until migration 0009 has run (db-migrate after merging), the table does not exist:
    # show no team news rather than break every reply.
    ready = conn.execute(
        "select to_regclass('soren.player_availability') is not null as ok").fetchone()["ok"]
    if team_ids and ready:
        rows = conn.execute(
            """with latest as (
                 select distinct on (season_id, player_key) *
                 from soren.player_availability where season_id = any(%s)
                 order by season_id, player_key, observed_at desc, id desc)
               select team_id, player_name, status, chance_next, news, minutes, team_games
               from latest
               where team_id = any(%s) and status in ('d', 'i', 's')
                 and team_games > 0 and minutes >= %s * team_games * 90
               order by team_id, minutes desc""",
            (list(seasons), list(team_ids), REGULAR_SHARE)).fetchall()
        for r in rows:
            news.setdefault(r["team_id"], []).append(r)
    return {"now": now, "upcoming": upcoming, "score": score, "sources": sources,
            "recent": recent, "synced": synced, "polymarket": polymarket,
            "team_news": news}


def _by_fixture(rows) -> list[tuple[dict, dict]]:
    out: dict[int, tuple[dict, dict]] = {}
    for r in rows:
        out.setdefault(r["id"], (r, {}))[1][r["family"]] = r
    return list(out.values())


def render_markdown(d: dict, competition: str, timezone: str, as_of: datetime | None = None,
                    recent_limit: int = 20) -> str:
    tz = ZoneInfo(timezone)
    as_of = as_of or datetime.now(UTC)
    synced = f"{d['synced']:%Y-%m-%d %H:%M} UTC" if d["synced"] else "never"
    L = [f"# Live forecasts — {competition}", "",
         f"_Generated {as_of:%Y-%m-%d %H:%M} UTC. Results last downloaded: {synced}. "
         "Statistics only (v0.1 models); no news, injuries or line-ups are used. "
         "This is research, not betting advice._", "",
         "## Upcoming matches", ""]
    fixtures = _by_fixture(d["upcoming"])
    if not fixtures:
        L.append("No forecasts stored for upcoming matches.")
    else:
        L += ["Home / draw / away chances from each model (latest revision, made before "
              "kickoff).", "",
              "| Kickoff (UK) | Match | Baseline | Elo | Dixon-Coles | Goals (DC) | "
              "Over 2.5 | Both score |", "|---|---|---|---|---|---|--:|--:|"]
        for fx, by in fixtures:
            cells = []
            for fam in ORDER:
                r = by.get(fam)
                cells.append("—" if r is None else "abstained" if r["abstained"] else
                             f"{_pct(r['p_home'])} / {_pct(r['p_draw'])} / {_pct(r['p_away'])}")
            dc = by.get("dixon-coles")
            mk = dc["markets"] if dc and not dc["abstained"] else {}
            goals = (f"{mk['exp_goals'][0]:.1f}–{mk['exp_goals'][1]:.1f}"
                     if "exp_goals" in mk else "—")
            L.append(f"| {fx['kickoff_utc'].astimezone(tz):%a %d %b %H:%M} | "
                     f"{fx['home']} v {fx['away']} | " + " | ".join(cells) +
                     f" | {goals} | {_pct(mk.get('over_2_5'))} | {_pct(mk.get('btts'))} |")
        reasons = {r["abstain_reason"] for fx, by in fixtures for r in by.values()
                   if r["abstained"]}
        if reasons:
            L += ["", "Abstentions: " + "; ".join(sorted(reasons))]
    L += ["", "## Scorecard (resolved live forecasts)", ""]
    if not d["score"]:
        L.append("No live forecast has been resolved yet.")
    else:
        L += ["Lower is better. Same scores as the backtest (`reports/evaluation_*.md`).", "",
              "| Model | Matches scored | RPS | Brier | Log loss |", "|---|--:|--:|--:|--:|"]
        for r in sorted(d["score"], key=lambda r: ORDER.index(r["family"])
                        if r["family"] in ORDER else 99):
            L.append(f"| `{r['model_version_id']}` | {r['n']} | {r['rps']:.4f} | "
                     f"{r['brier']:.4f} | {r['log_loss']:.4f} |")
        L += ["", "Small samples swing a lot; compare with the backtest, not week to week."]
    if d["sources"]:
        two = sum(1 for s in d["sources"] if s["k"] >= 2)
        total = len(d["sources"])
        L += ["", f"Results used for scoring: {total}, of which {two} confirmed by two "
              f"independent sources and {total - two} so far by one source only "
              "(the second source, football-data.co.uk, updates about weekly)."]
    agreeing = {s["fixture_id"]: [p for p in (s["providers"] or []) if p] for s in d["sources"]}
    rec = _by_fixture(d["recent"])[:recent_limit]
    if rec:
        L += ["", "## Recent results", "",
              "Chance each model gave to what actually happened.", "",
              "| Date | Match | Score | Baseline | Elo | Dixon-Coles | Sources |",
              "|---|---|---|--:|--:|--:|---|"]
        for fx, by in rec:
            cells = ["—" if fam not in by else "abstained" if by[fam]["abstained"]
                     else _pct(by[fam]["p_actual"]) for fam in ORDER]
            provs = sorted(agreeing.get(fx["id"], []),
                           key=lambda p: list(SOURCES).index(p) if p in SOURCES else 99)
            src = ", ".join(SOURCES.get(p, p) for p in provs) or "—"
            L.append(f"| {fx['kickoff_utc'].astimezone(tz):%d %b} | {fx['home']} v "
                     f"{fx['away']} | {fx['home_goals']}-{fx['away_goals']} | "
                     + " | ".join(cells) + f" | {src} |")
    return "\n".join(L) + "\n"

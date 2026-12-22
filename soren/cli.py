"""Soren command line — the manual fallback for every critical operation.

    soren db migrate
    soren ingest history --competition en.1 [--from 2010-11] [--to 2025-26] [--dry-run]
    soren ingest current --competition en.1
    soren ingest confirm --competition en.1
    soren report coverage --competition en.1
    soren providers check
    soren forecast live --competition en.1
    soren resolve --competition en.1
    soren report live --competition en.1
    soren health --competition en.1
    soren backup export --out DIR | verify DIR | restore DIR --database-url ADMIN_URL
    soren backtest run --competition en.1 [--from 2014-15] [--to 2025-26] [--store]
    soren ingest odds --competition en.1 [--from 2010-11] [--to 2026-27]
    soren report market --competition en.1
    soren telegram poll [--listen SECONDS] | briefing --competition en.1
    soren status
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from soren.config import ROOT, get_competition, get_settings
from soren.errors import JobAlreadyRunningError, SorenError
from soren.http import Budget, ProviderClient


def current_season(today: date | None = None) -> str:
    today = today or datetime.now(UTC).date()
    y = today.year if today.month >= 7 else today.year - 1
    return f"{y}-{(y + 1) % 100:02d}"


def _budget(provider: str, conn=None) -> Budget:
    from soren.db.repository import requests_today

    used = requests_today(conn, provider) if conn is not None else 0
    return Budget(provider, get_settings().budgets[provider], used=used)


def cmd_db_migrate(args) -> int:
    from soren.db.connection import connect
    from soren.db.migrate import migrate

    with connect(args.database_url or get_settings().require_db(), autocommit=True) as conn:
        applied = migrate(conn)
    print("applied:", ", ".join(applied) if applied else "nothing (up to date)")
    return 0


def cmd_ingest_history(args) -> int:
    from soren.identity import TeamRegistry
    from soren.jobs.ingest_history import ingest_history, season_summary
    from soren.providers import openfootball as of

    comp = get_competition(args.competition)
    registry = TeamRegistry.load(comp.code)
    seasons = of.seasons_between(args.from_season or comp.history_from,
                                 args.to_season or previous_season())
    settings = get_settings()

    if args.dry_run:
        from soren.jobs.ingest_history import fetch_and_parse
        from soren.reports.coverage import coverage_from_summary, render_markdown

        client = ProviderClient(of.PROVIDER, _budget(of.PROVIDER), cache_dir=settings.cache_dir,
                                cache_ttl_seconds=6 * 3600)
        summary: dict = {"seasons": {}}
        for s in seasons:
            try:
                _, _, parsed = fetch_and_parse(client, comp, registry, s)
            except SorenError as e:
                print(f"{s}: {e}")
                summary["seasons"][s] = {"available": False}
                continue
            summary["seasons"][s] = season_summary(parsed)
            print(f"{s}: {len(parsed.matches)} fixtures, issues={summary['seasons'][s]['issues']}")
        rows, issues = coverage_from_summary(summary)
        print()
        print(render_markdown(comp.code, "OpenFootball (dry run, not stored)", rows, issues))
        return 0

    from soren.db.connection import connect
    from soren.db.repository import record_request
    from soren.jobs.runs import job_run

    url = settings.require_db()
    with connect(url, autocommit=True) as runs_conn, connect(url) as conn:
        try:
            with job_run(runs_conn, f"ingest_history:{comp.code}", trigger=args.trigger,
                         params={"seasons": seasons}) as run:
                client = ProviderClient(
                    of.PROVIDER, _budget(of.PROVIDER, runs_conn),
                    on_request=lambda r: record_request(runs_conn, run.id, r),
                )
                ingest_history(conn, client, comp, registry, seasons, summary=run.summary)
        except JobAlreadyRunningError as e:
            print(f"skipped: {e}")
            return 3
    return 0


def previous_season(today: date | None = None) -> str:
    y = int(current_season(today)[:4]) - 1
    return f"{y}-{(y + 1) % 100:02d}"


def cmd_ingest_current(args) -> int:
    from soren.db.connection import connect
    from soren.db.repository import record_request
    from soren.identity import TeamRegistry
    from soren.jobs.ingest_current import ingest_current
    from soren.jobs.runs import job_run
    from soren.providers import fpl

    comp = get_competition(args.competition)
    if "fpl" not in comp.providers:
        raise SorenError(f"{comp.code} has no FPL feed configured")
    registry = TeamRegistry.load(comp.code)
    season = current_season()
    url = get_settings().require_db()
    with connect(url, autocommit=True) as runs_conn, connect(url) as conn:
        try:
            with job_run(runs_conn, f"ingest_current:{comp.code}", trigger=args.trigger,
                         params={"season": season, "provider": "fpl"}) as run:
                client = fpl.make_client(
                    _budget(fpl.PROVIDER, runs_conn),
                    on_request=lambda r: record_request(runs_conn, run.id, r))
                ingest_current(conn, client, comp, registry, season, summary=run.summary)
        except JobAlreadyRunningError as e:
            print(f"skipped: {e}")
            return 3
    return 0


def cmd_ingest_confirm(args) -> int:
    from soren.db.connection import connect
    from soren.db.repository import record_request
    from soren.identity import TeamRegistry
    from soren.jobs.confirm_results import confirm_results
    from soren.jobs.runs import job_run
    from soren.providers import football_data_uk as fduk

    comp = get_competition(args.competition)
    registry = TeamRegistry.load(comp.code)
    season = current_season()
    url = get_settings().require_db()
    with connect(url, autocommit=True) as runs_conn, connect(url) as conn:
        try:
            with job_run(runs_conn, f"confirm_results:{comp.code}", trigger=args.trigger,
                         params={"season": season, "provider": fduk.PROVIDER}) as run:
                client = fduk.make_client(
                    _budget(fduk.PROVIDER, runs_conn),
                    on_request=lambda r: record_request(runs_conn, run.id, r))
                confirm_results(conn, client, comp, registry, season, summary=run.summary)
        except JobAlreadyRunningError as e:
            print(f"skipped: {e}")
            return 3
    return 0


def cmd_ingest_odds(args) -> int:
    from soren.db.connection import connect
    from soren.db.repository import record_request
    from soren.identity import TeamRegistry
    from soren.jobs.ingest_odds import ingest_odds
    from soren.jobs.runs import job_run
    from soren.providers import football_data_uk as fduk
    from soren.providers import openfootball as of

    comp = get_competition(args.competition)
    registry = TeamRegistry.load(comp.code)
    seasons = of.seasons_between(args.from_season or comp.history_from,
                                 args.to_season or current_season())
    url = get_settings().require_db()
    # autocommit: each season's `conn.transaction()` commits on its own, so a run cut
    # off by the time limit keeps the seasons it finished and a rerun carries on.
    with connect(url, autocommit=True) as runs_conn, connect(url, autocommit=True) as conn:
        try:
            with job_run(runs_conn, f"ingest_odds:{comp.code}", trigger=args.trigger,
                         params={"seasons": seasons}) as run:
                client = fduk.make_client(
                    _budget(fduk.ODDS_PROVIDER, runs_conn), provider=fduk.ODDS_PROVIDER,
                    on_request=lambda r: record_request(runs_conn, run.id, r))
                ingest_odds(conn, client, comp, registry, seasons, current_season(),
                            summary=run.summary)
        except JobAlreadyRunningError as e:
            print(f"skipped: {e}")
            return 3
    return 0


def cmd_report_market(args) -> int:
    from soren.db.connection import connect
    from soren.evaluation.market import load, render

    comp = get_competition(args.competition)
    with connect(get_settings().require_db()) as conn:
        md = render(*load(conn, comp.code), comp.code)
    out = Path(args.out or ROOT / "reports" / f"market_{comp.code}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    print(md)
    print(f"written to {out}")
    return 0


def cmd_report_coverage(args) -> int:
    from soren.db.connection import connect
    from soren.reports.coverage import confirmed_from_db, coverage_from_db, render_markdown

    with connect(get_settings().require_db()) as conn:
        rows, issues = coverage_from_db(conn, args.competition)
        confirmed = confirmed_from_db(conn, args.competition)
    md = render_markdown(args.competition, "the Soren database (OpenFootball + FPL)", rows,
                         issues, confirmed=confirmed)
    out = Path(args.out or ROOT / "reports" / f"dataset_coverage_{args.competition}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    print(md)
    print(f"written to {out}")
    return 0


def cmd_polymarket_probe(args) -> int:
    """D-023 discovery: print what Polymarket publishes for the Premier League. Stores
    nothing and needs no database."""
    from soren.providers import polymarket as pm

    client = pm.make_client(Budget(pm.PROVIDER, 40), max_attempts=2)
    summary = pm.probe(client)
    print(json.dumps(summary, indent=2, default=str)[:4000])
    return 0 if summary.get("events") else 1


def cmd_polymarket_collect(args) -> int:
    """D-023: store Polymarket match prices in the windows before kickoff."""
    from soren.db.connection import connect
    from soren.db.repository import record_request
    from soren.identity import TeamRegistry
    from soren.jobs.collect_polymarket import collect
    from soren.jobs.runs import job_run
    from soren.providers import polymarket as pm

    comp = get_competition(args.competition)
    registry = TeamRegistry.load(comp.code)
    url = get_settings().require_db()
    with connect(url, autocommit=True) as runs_conn, connect(url, autocommit=True) as conn:
        try:
            with job_run(runs_conn, f"polymarket_collect:{comp.code}",
                         trigger=args.trigger) as run:
                client = pm.make_client(
                    _budget(pm.PROVIDER, runs_conn), max_attempts=2,
                    on_request=lambda r: record_request(runs_conn, run.id, r))
                collect(conn, client, comp, registry, summary=run.summary)
        except JobAlreadyRunningError as e:
            print(f"skipped: {e}")
            return 3
    return 0


def cmd_polymarket_backfill(args) -> int:
    """D-024: read back Polymarket's past EPL match prices (resumable)."""
    from soren.db.connection import connect
    from soren.db.repository import record_request
    from soren.identity import TeamRegistry
    from soren.jobs.backfill_polymarket import backfill
    from soren.jobs.runs import job_run
    from soren.providers import polymarket as pm

    comp = get_competition(args.competition)
    registry = TeamRegistry.load(comp.code)
    url = get_settings().require_db()
    with connect(url, autocommit=True) as runs_conn, connect(url, autocommit=True) as conn:
        try:
            with job_run(runs_conn, f"polymarket_backfill:{comp.code}",
                         trigger=args.trigger) as run:
                client = ProviderClient(
                    pm.HISTORY_PROVIDER, _budget(pm.HISTORY_PROVIDER, runs_conn),
                    max_attempts=3,
                    on_request=lambda r: record_request(runs_conn, run.id, r))
                backfill(conn, client, comp, registry, max_matches=args.max_matches,
                         max_minutes=args.max_minutes, summary=run.summary)
        except JobAlreadyRunningError as e:
            print(f"skipped: {e}")
            return 3
    return 0


def cmd_report_polymarket(args) -> int:
    from soren.db.connection import connect
    from soren.evaluation.polymarket import load, render

    comp = get_competition(args.competition)
    with connect(get_settings().require_db()) as conn:
        md = render(*load(conn, comp.code), comp.code)
    out = Path(args.out or ROOT / "reports" / f"polymarket_history_{comp.code}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    print(md)
    print(f"written to {out}")
    return 0


def cmd_report_live_markets(args) -> int:
    from soren.db.connection import connect
    from soren.evaluation.live_three_way import load, render

    comp = get_competition(args.competition)
    since = date.fromisoformat(args.since) if args.since else None
    with connect(get_settings().require_db()) as conn:
        md = render(load(conn, comp.code, since), comp.code, datetime.now(UTC))
    out = Path(args.out or ROOT / "reports" / f"live_markets_{comp.code}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    print(md)
    print(f"written to {out}")
    return 0


def cmd_providers_check(args) -> int:
    from soren.providers import api_football, football_data
    from soren.providers import openfootball as of

    settings = get_settings()
    comp = get_competition(args.competition)
    results: dict[str, dict] = {}

    def attempt(name, fn):
        try:
            results[name] = {"ok": True, **fn()}
        except SorenError as e:
            results[name] = {"ok": False, "error": str(e)}

    def openfootball_check():
        client = ProviderClient(of.PROVIDER, Budget(of.PROVIDER, 2), max_attempts=1)
        resp = of.fetch_season(client, current_season(), str(comp.providers["openfootball"]))
        return {"url": resp.url, "bytes": len(resp.body), "matches": len(resp.json()["matches"])}

    attempt("openfootball", openfootball_check)

    from soren.providers import fpl

    attempt("fpl", lambda: fpl.check(fpl.make_client(Budget(fpl.PROVIDER, 2), max_attempts=1)))
    if settings.api_football_key:
        af = api_football.make_client(settings.api_football_key,
                                      Budget(api_football.PROVIDER, 3), max_attempts=1)
        attempt("api_football", lambda: api_football.check_status(af))
        if results["api_football"]["ok"]:
            attempt("api_football_season", lambda: api_football.check_season_access(
                af, int(comp.providers["api_football"]),
                datetime.now(UTC).date().isoformat()))
            season = results["api_football_season"]
            if season.get("ok") and season.get("season_access") is False:
                # Free plan cannot read the current season. Not a failure: by D-010/D-011
                # current-season data comes from the free FPL feed, not API-Football.
                season["ok"] = None
                season["note"] = "free plan cannot read current season; not used (D-010)"
    else:
        results["api_football"] = {"ok": False, "error": "API_FOOTBALL_KEY not set"}
    # Second results source (D-009, chosen 2026-12-12). It only confirms results, so an
    # outage is reported but does not fail the check (FPL remains the primary source).
    from soren.identity import TeamRegistry
    from soren.providers import football_data_uk as fduk

    attempt("football_data_uk", lambda: {
        "role": "second source (D-009)",
        **fduk.check(current_season(), TeamRegistry.load(comp.code))})
    if results["football_data_uk"]["ok"] is False:
        results["football_data_uk"]["ok"] = None
    if settings.football_data_org_token:
        attempt("football_data_org", lambda: football_data.check_competition(
            football_data.make_client(settings.football_data_org_token,
                                      Budget(football_data.PROVIDER, 1), max_attempts=1),
            str(comp.providers["football_data_org"])))
    else:
        # Optional verification source (brief): absence is reported, not a failure.
        results["football_data_org"] = {"ok": None,
                                        "skipped": "optional; FOOTBALL_DATA_ORG_TOKEN not set"}
    print(json.dumps(results, indent=2, default=str))
    return 0 if all(r["ok"] is not False for r in results.values()) else 1


def cmd_backtest_run(args) -> int:
    from soren.db.connection import connect
    from soren.evaluation.backtest import run_backtest
    from soren.evaluation.data import load_finished
    from soren.jobs.runs import job_run
    from soren.providers.openfootball import seasons_between
    from soren.reports.evaluation import render_markdown, summarise

    comp = get_competition(args.competition)
    url = get_settings().require_db()
    seasons = seasons_between(args.from_season, args.to_season or current_season())
    # The baseline must come first: other models are compared against it.
    models = _default_models()
    with connect(url, autocommit=True) as runs_conn, connect(url) as conn:
        try:
            with job_run(runs_conn, f"backtest:{comp.code}", trigger=args.trigger,
                         params={"seasons": seasons,
                                 "models": [m.version_id for m in models]}) as run:
                df = load_finished(conn, comp.code)
                print(f"{len(df)} finished matches loaded "
                      f"({df.season.min()} to {df.season.max()})")
                res = run_backtest(df, models, seasons, comp.code, progress=print)
                s = summarise(res)
                run.summary.update({"held_out": s["held_out_matches"],
                                    "common_subset": s["common_subset"]})
                if args.store:
                    from soren.evaluation.ledger import store_backtest

                    stored = store_backtest(conn, res)
                    run.summary["stored"] = stored
                    print("stored in ledger (new rows):", stored)
        except JobAlreadyRunningError as e:
            print(f"skipped: {e}")
            return 3
    md = render_markdown(s, "the Soren database (finished matches only)")
    out = Path(args.out or ROOT / "reports" / f"evaluation_{comp.code}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    print(md)
    print(f"written to {out}")
    if s["common_subset"] < args.min_matches:
        print(f"error: only {s['common_subset']} matches in the common set; "
              f"need at least {args.min_matches}", file=sys.stderr)
        return 1
    return 0


def _default_models():
    from soren.models.dixon_coles import DixonColes
    from soren.models.elo import Elo
    from soren.models.frequency import LeagueFrequency

    # Same versions as the backtest: only evaluated models forecast live.
    return [LeagueFrequency(), Elo(), DixonColes()]


def cmd_forecast_live(args) -> int:
    from datetime import timedelta

    from soren.db.connection import connect
    from soren.jobs.runs import job_run
    from soren.live.forecast import run_live_forecasts

    comp = get_competition(args.competition)
    url = get_settings().require_db()
    with connect(url, autocommit=True) as runs_conn, connect(url) as conn:
        try:
            with job_run(runs_conn, f"forecast_live:{comp.code}", trigger=args.trigger,
                         params={"days": args.days}) as run:
                run.summary.update(run_live_forecasts(
                    conn, comp.code, current_season(), _default_models(),
                    horizon=timedelta(days=args.days)))
        except JobAlreadyRunningError as e:
            print(f"skipped: {e}")
            return 3
    return 0


def cmd_resolve(args) -> int:
    from soren.db.connection import connect
    from soren.jobs.runs import job_run
    from soren.live.resolve import resolve

    comp = get_competition(args.competition)
    url = get_settings().require_db()
    with connect(url, autocommit=True) as runs_conn, connect(url) as conn:
        try:
            with job_run(runs_conn, f"resolve:{comp.code}", trigger=args.trigger) as run:
                run.summary.update(resolve(conn, comp.code))
        except JobAlreadyRunningError as e:
            print(f"skipped: {e}")
            return 3
    return 0


def cmd_report_live(args) -> int:
    from soren.db.connection import connect
    from soren.reports.live import gather, render_markdown

    comp = get_competition(args.competition)
    with connect(get_settings().require_db()) as conn:
        md = render_markdown(gather(conn, comp.code), comp.code, comp.timezone)
    out = Path(args.out or ROOT / "reports" / f"live_{comp.code}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    print(md)
    print(f"written to {out}")
    return 0


def cmd_health(args) -> int:
    from soren.db.connection import connect
    from soren.ops.health import render, run_health

    comp = get_competition(args.competition)
    with connect(get_settings().require_db()) as conn:
        checks = run_health(conn, comp.code, current_season(),
                            [m.version_id for m in _default_models()])
    print(render(checks))
    failed = [c for c in checks if not c.ok]
    print("HEALTHY" if not failed else f"UNHEALTHY: {len(failed)} check(s) failed")
    return 1 if failed else 0


def _telegram(args, job: str, work) -> int:
    from soren.db.connection import connect
    from soren.jobs.runs import job_run
    from soren.ops.health import run_health
    from soren.telegram.api import TelegramAPI
    from soren.telegram.bot import Context
    from soren.telegram.settings import bot_settings

    s = bot_settings()
    if not s.token:
        print("skipped: TELEGRAM_BOT_TOKEN is not set")
        return 0
    if not s.allowed_user_ids:
        print("warning: TELEGRAM_ALLOWED_USER_IDS is empty, so nobody gets answers")
    comp = get_competition(args.competition)
    url = get_settings().require_db()
    api = TelegramAPI(s.token)
    try:
        with connect(url, autocommit=True) as runs_conn, connect(url, autocommit=True) as conn:
            model_ids = [m.version_id for m in _default_models()]
            ctx = Context(conn, s, comp.code,
                          lambda: run_health(conn, comp.code, current_season(), model_ids))
            try:
                with job_run(runs_conn, job, trigger=args.trigger) as run:
                    print(f"bot: @{api.username()}")   # public name, to check the right bot
                    try:
                        run.summary.update(work(api, ctx))
                    finally:
                        # counts and Telegram's error reasons only, never message text
                        print(json.dumps(run.summary, default=str))
            except JobAlreadyRunningError as e:
                print(f"skipped: {e}")
    finally:
        api.close()
    return 0


def cmd_telegram_poll(args) -> int:
    from soren.telegram.bot import poll, send_alerts
    from soren.telegram.settings import bot_settings

    def work(api, ctx):
        out = poll(api, ctx, listen_seconds=args.listen)
        if bot_settings().briefings_enabled:   # D-025: pre-match notes and verdicts
            ctx._data = None
            out["alerts"] = send_alerts(api, ctx, datetime.now(UTC))
        return out

    return _telegram(args, "telegram_poll", work)


def cmd_telegram_serve(args) -> int:
    from soren.telegram.server import serve

    return serve(get_competition(args.competition).code)


def cmd_telegram_webhook(args) -> int:
    """Fallback for D-027: `delete` hands messages back to the 10-minute polling job."""
    from soren.telegram.api import TelegramAPI
    from soren.telegram.settings import bot_settings

    s = bot_settings()
    if not s.token:
        print("skipped: TELEGRAM_BOT_TOKEN is not set")
        return 0
    api = TelegramAPI(s.token)
    try:
        if args.action == "delete":
            api.delete_webhook()
            print("webhook removed: the polling job answers messages again")
        url = api.webhook_url()
        # Show only the host, never the path or any secret.
        host = url.split("/")[2] if url.count("/") >= 2 else ""
        print(f"webhook: {'on, pointing at ' + host if url else 'off (polling mode)'}")
    finally:
        api.close()
    return 0


def cmd_telegram_briefing(args) -> int:
    from soren.telegram.bot import send_briefings
    from soren.telegram.settings import bot_settings

    if not bot_settings().briefings_enabled:
        print("skipped: briefings are off (set repository variable TELEGRAM_ENABLED to 1)")
        return 0
    return _telegram(args, "telegram_briefing",
                     lambda api, ctx: send_briefings(api, ctx, datetime.now(UTC)))


def cmd_backup_export(args) -> int:
    from soren.db.connection import connect
    from soren.ops.backup import export_backup

    with connect(get_settings().require_db()) as conn:
        m = export_backup(conn, Path(args.out))
    for t, meta in m["tables"].items():
        print(f"{t:<22} {meta['rows']:>8} rows  {meta['sha256'][:12]}")
    print(f"backup written to {args.out} ({m['exported_at']})")
    return 0


def cmd_backup_verify(args) -> int:
    from soren.ops.backup import verify_backup

    try:
        m = verify_backup(Path(args.dir))
    except (OSError, ValueError) as e:
        print(f"error: backup is NOT valid: {e}", file=sys.stderr)
        return 1
    print(f"backup OK: {len(m['tables'])} tables, exported {m['exported_at']}")
    return 0


def cmd_backup_restore(args) -> int:
    from soren.db.connection import connect
    from soren.ops.backup import restore_backup

    with connect(args.database_url, autocommit=True) as conn:
        try:
            rows = restore_backup(conn, Path(args.dir))
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
    print("restored:", json.dumps(rows))
    return 0


def cmd_status(args) -> int:
    from soren.db.connection import connect

    with connect(get_settings().require_db()) as conn:
        rows = conn.execute(
            """select id, job, trigger, status, error_kind, started_at, finished_at
               from soren.agent_runs order by id desc limit %s""", (args.limit,)).fetchall()
    for r in rows:
        print(f"#{r['id']:<5} {r['job']:<28} {r['trigger']:<8} {r['status']:<10} "
              f"{r['started_at']:%Y-%m-%d %H:%M} {r['error_kind'] or ''}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="soren", description="Soren — intelligence in play.")
    sub = p.add_subparsers(dest="cmd", required=True)

    db = sub.add_parser("db").add_subparsers(dest="sub", required=True)
    m = db.add_parser("migrate", help="apply SQL migrations")
    m.add_argument("--database-url", help="admin connection (defaults to DATABASE_URL)")
    m.set_defaults(fn=cmd_db_migrate)

    ing = sub.add_parser("ingest").add_subparsers(dest="sub", required=True)
    h = ing.add_parser("history", help="ingest OpenFootball historical seasons")
    h.add_argument("--competition", default="en.1")
    h.add_argument("--from", dest="from_season")
    h.add_argument("--to", dest="to_season")
    h.add_argument("--dry-run", action="store_true", help="fetch and validate; store nothing")
    h.add_argument("--trigger", default="cli", choices=["cli", "manual", "schedule"])
    h.set_defaults(fn=cmd_ingest_history)

    cur = ing.add_parser("current", help="sync the current season from the FPL feed")
    cur.add_argument("--competition", default="en.1")
    cur.add_argument("--trigger", default="cli", choices=["cli", "manual", "schedule"])
    cur.set_defaults(fn=cmd_ingest_current)

    cf = ing.add_parser("confirm", help="confirm results with football-data.co.uk (D-009)")
    cf.add_argument("--competition", default="en.1")
    cf.add_argument("--trigger", default="cli", choices=["cli", "manual", "schedule"])
    cf.set_defaults(fn=cmd_ingest_confirm)

    od = ing.add_parser("odds", help="bookmaker odds as an evaluation yardstick (D-016)")
    od.add_argument("--competition", default="en.1")
    od.add_argument("--from", dest="from_season")
    od.add_argument("--to", dest="to_season")
    od.add_argument("--trigger", default="cli")
    od.set_defaults(fn=cmd_ingest_odds)

    rep = sub.add_parser("report").add_subparsers(dest="sub", required=True)
    mr = rep.add_parser("market", help="Soren vs the bookmaker market (D-016)")
    mr.add_argument("--competition", default="en.1")
    mr.add_argument("--out")
    mr.set_defaults(fn=cmd_report_market)
    rp = rep.add_parser("polymarket", help="Polymarket past prices vs bookmakers (D-024)")
    rp.add_argument("--competition", default="en.1")
    rp.add_argument("--out")
    rp.set_defaults(fn=cmd_report_polymarket)
    lm = rep.add_parser("live-markets",
                        help="live calls: Soren vs Polymarket vs bookmaker, per match")
    lm.add_argument("--competition", default="en.1")
    lm.add_argument("--since", help="first match date, YYYY-MM-DD")
    lm.add_argument("--out")
    lm.set_defaults(fn=cmd_report_live_markets)
    c = rep.add_parser("coverage", help="write the dataset coverage report")
    c.add_argument("--competition", default="en.1")
    c.add_argument("--out")
    c.set_defaults(fn=cmd_report_coverage)

    lv = rep.add_parser("live", help="upcoming live forecasts + scorecard")
    lv.add_argument("--competition", default="en.1")
    lv.add_argument("--out")
    lv.set_defaults(fn=cmd_report_live)

    fc = sub.add_parser("forecast").add_subparsers(dest="sub", required=True)
    fl = fc.add_parser("live", help="store live forecasts for the coming days")
    fl.add_argument("--competition", default="en.1")
    fl.add_argument("--days", type=int, default=7)
    fl.add_argument("--trigger", default="cli", choices=["cli", "manual", "schedule"])
    fl.set_defaults(fn=cmd_forecast_live)

    rs = sub.add_parser("resolve", help="resolve finished matches and score live forecasts")
    rs.add_argument("--competition", default="en.1")
    rs.add_argument("--trigger", default="cli", choices=["cli", "manual", "schedule"])
    rs.set_defaults(fn=cmd_resolve)

    pm = sub.add_parser("polymarket").add_subparsers(dest="sub", required=True)
    pp = pm.add_parser("probe", help="list Polymarket's EPL markets as published (D-023)")
    pp.set_defaults(fn=cmd_polymarket_probe)
    pcl = pm.add_parser("collect", help="store Polymarket match prices before kickoff (D-023)")
    pcl.add_argument("--competition", default="en.1")
    # Must be one of agent_runs.trigger's allowed values (migration 0001).
    pcl.add_argument("--trigger", default="cli", choices=["schedule", "manual", "cli", "test"])
    pcl.set_defaults(fn=cmd_polymarket_collect)
    pb = pm.add_parser("backfill", help="read back past Polymarket match prices (D-024)")
    pb.add_argument("--competition", default="en.1")
    pb.add_argument("--max-matches", type=int, default=None)
    pb.add_argument("--max-minutes", type=float, default=None,
                    help="stop cleanly between matches after this many minutes")
    pb.add_argument("--trigger", default="cli", choices=["schedule", "manual", "cli", "test"])
    pb.set_defaults(fn=cmd_polymarket_backfill)

    prov = sub.add_parser("providers").add_subparsers(dest="sub", required=True)
    pc = prov.add_parser("check", help="verify access to each data provider")
    pc.add_argument("--competition", default="en.1")
    pc.set_defaults(fn=cmd_providers_check)

    bt = sub.add_parser("backtest").add_subparsers(dest="sub", required=True)
    br = bt.add_parser("run", help="walk-forward backtest of all models + evaluation report")
    br.add_argument("--competition", default="en.1")
    br.add_argument("--from", dest="from_season", default="2014-15")
    br.add_argument("--to", dest="to_season", help="last held-out season (default: current)")
    br.add_argument("--store", action="store_true", help="write forecasts to the ledger")
    br.add_argument("--min-matches", type=int, default=300)
    br.add_argument("--out")
    br.add_argument("--trigger", default="cli", choices=["cli", "manual", "schedule"])
    br.set_defaults(fn=cmd_backtest_run)

    bk = sub.add_parser("backup").add_subparsers(dest="sub", required=True)
    be = bk.add_parser("export", help="save every table (gzipped CSV + manifest)")
    be.add_argument("--out", required=True)
    be.set_defaults(fn=cmd_backup_export)
    bv = bk.add_parser("verify", help="check a backup against its manifest")
    bv.add_argument("dir")
    bv.set_defaults(fn=cmd_backup_verify)
    br2 = bk.add_parser("restore", help="EMERGENCY: load a backup into an empty database")
    br2.add_argument("dir")
    br2.add_argument("--database-url", required=True, help="admin connection")
    br2.set_defaults(fn=cmd_backup_restore)

    hc = sub.add_parser("health", help="fail if data, jobs or forecasts are not healthy")
    hc.add_argument("--competition", default="en.1")
    hc.set_defaults(fn=cmd_health)

    tg = sub.add_parser("telegram").add_subparsers(dest="sub", required=True)
    tp = tg.add_parser("poll", help="answer new Telegram messages (private bot, D-017)")
    tp.add_argument("--competition", default="en.1")
    tp.add_argument("--listen", type=int, default=0,
                    help="keep listening this many seconds (replies within seconds)")
    tp.add_argument("--trigger", default="cli")
    tp.set_defaults(fn=cmd_telegram_poll)
    tb = tg.add_parser("briefing", help="send today's briefing once per day")
    tb.add_argument("--competition", default="en.1")
    tb.add_argument("--trigger", default="cli")
    tb.set_defaults(fn=cmd_telegram_briefing)
    ts = tg.add_parser("serve", help="always-on bot: replies within seconds (D-027)")
    ts.add_argument("--competition", default="en.1")
    ts.set_defaults(fn=cmd_telegram_serve)
    tw = tg.add_parser("webhook", help="show or remove the always-on bot's webhook")
    tw.add_argument("action", choices=["info", "delete"])
    tw.set_defaults(fn=cmd_telegram_webhook)

    st = sub.add_parser("status", help="recent job runs")
    st.add_argument("--limit", type=int, default=20)
    st.set_defaults(fn=cmd_status)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except SorenError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

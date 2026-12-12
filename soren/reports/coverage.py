"""Dataset coverage report — generated from data, never typed by hand."""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg

COLUMNS = ("season", "fixtures", "finished", "scheduled", "result_unavailable", "with_ht",
           "with_time", "first_date", "last_date")


def coverage_from_db(conn: psycopg.Connection, competition: str) -> tuple[list[dict], list[dict]]:
    seasons = conn.execute(
        """select s.label as season, count(f.id) as fixtures,
                  count(*) filter (where f.status='finished') as finished,
                  count(*) filter (where f.status='scheduled') as scheduled,
                  count(*) filter (where f.status='result_unavailable') as result_unavailable,
                  count(f.home_goals_ht) as with_ht, count(f.kickoff_utc) as with_time,
                  min(f.kickoff_date) as first_date, max(f.kickoff_date) as last_date
           from soren.seasons s left join soren.fixtures f on f.season_id = s.id
           where s.competition_code = %s group by s.label order by s.label""",
        (competition,),
    ).fetchall()
    issues = conn.execute(
        """select season, code, action, count(*) as n, min(detail) as example
           from soren.data_quality_issues where competition = %s
             and snapshot_id in (  -- latest snapshot per season only
               select distinct on (resource) id from soren.source_snapshots
               where resource like %s order by resource, last_retrieved_at desc)
           group by season, code, action order by season, code""",
        (competition, f"season:{competition}:%"),
    ).fetchall()
    return seasons, issues


def coverage_from_summary(summary: dict) -> tuple[list[dict], list[dict]]:
    rows, issues = [], []
    for season, s in sorted(summary.get("seasons", {}).items()):
        if not s.get("available"):
            continue
        st = s["status"]
        rows.append({
            "season": season, "fixtures": s["fixtures"], "finished": st.get("finished", 0),
            "scheduled": st.get("scheduled", 0),
            "result_unavailable": st.get("result_unavailable", 0),
            "with_ht": s["with_ht"], "with_time": s["with_time"],
            "first_date": s["first_date"], "last_date": s["last_date"],
        })
        for k, n in s["issues"].items():
            code, action = k.split(":")
            issues.append({"season": season, "code": code, "action": action, "n": n,
                           "example": ""})
    return rows, issues


def render_markdown(competition: str, source: str, rows: list[dict], issues: list[dict],
                    generated_at: datetime | None = None) -> str:
    generated_at = generated_at or datetime.now(UTC)
    tot = {c: sum(int(r[c]) for r in rows) for c in COLUMNS[1:7]}
    out = [
        f"# Dataset coverage — {competition}",
        "",
        f"_Generated {generated_at.strftime('%Y-%m-%d %H:%M UTC')} from {source}. "
        "This file is produced by `soren report coverage`; do not edit by hand._",
        "",
        f"- Seasons: **{len(rows)}**",
        f"- Fixtures: **{tot['fixtures']}** — finished (score from source, not yet cross-verified): "
        f"**{tot['finished']}**, scheduled: {tot['scheduled']}, "
        f"kickoff passed but no result at source: {tot['result_unavailable']}",
        f"- Half-time score present: {tot['with_ht']} of {tot['finished']} finished",
        f"- Kickoff time present: {tot['with_time']} of {tot['fixtures']}",
        "",
        "| " + " | ".join(COLUMNS) + " |",
        "|" + "---|" * len(COLUMNS),
    ]
    for r in rows:
        out.append("| " + " | ".join(str(r[c]) for c in COLUMNS) + " |")
    out += ["", "## Data-quality issues", ""]
    if not issues:
        out.append("None recorded.")
    else:
        out += ["| season | code | action | count | example |", "|---|---|---|---|---|"]
        for i in issues:
            ex = (i.get("example") or "").replace("|", "\\|")
            out.append(f"| {i['season']} | {i['code']} | {i['action']} | {i['n']} | {ex} |")
    return "\n".join(out) + "\n"

"""Poll Telegram for new messages and answer them; send the daily briefing.

Safety rules (D-017):
* Only private chats with an allowlisted Telegram user id get answers. Anyone else gets a
  single "this bot is private" reply (once per chat, ever) and nothing more.
* Each update is recorded before it is handled, so a repeated poll cannot answer twice.
* The bot only reads from Soren's database; it can never change forecasts or results.
  Its one data write is a paper position Dan opens with /paper (D-028, append-only).
* Message text is never stored or printed; run logs show counts only.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
from psycopg.types.json import Jsonb

from soren.reports.live import gather
from soren.telegram import content, look, paper
from soren.telegram.api import TelegramAPI, TelegramError, Update
from soren.telegram.chat import answer
from soren.telegram.look import esc
from soren.telegram.settings import BotSettings

OFFSET_KEY = "poll_offset"
PRIVATE = ("This is a private bot. Your Telegram user id is {uid}. If you should have "
           "access, ask the owner to add that number.")
AI_OFF_NOTE = "(Typed questions get a simple reply while the AI chat is off or at its daily limit.)"


@dataclass
class Context:
    conn: object                       # autocommit connection
    settings: BotSettings
    competition: str
    health: Callable[[], list]         # returns health checks (called only when needed)
    llm_transport: httpx.BaseTransport | None = None
    fetch_book: Callable | None = None     # Polymarket order book read (tests inject one)
    send_errors: list[str] = field(default_factory=list)   # Telegram's reasons, no text
    _data: dict | None = field(default=None, repr=False)

    def data(self) -> dict:
        if self._data is None:
            self._data = gather(self.conn, self.competition)
        return self._data


def _offset(conn) -> int | None:
    row = conn.execute("select value from soren.telegram_state where key=%s",
                       (OFFSET_KEY,)).fetchone()
    return int(row["value"]) if row else None


def _save_offset(conn, offset: int) -> None:
    conn.execute(
        "insert into soren.telegram_state (key, value) values (%s, %s) on conflict (key) "
        "do update set value=excluded.value, updated_at=now()", (OFFSET_KEY, Jsonb(offset)))


def _record(conn, u: Update, allowed: bool) -> bool:
    m = u.message
    row = conn.execute(
        "insert into soren.telegram_updates (update_id, user_id, chat_id, chat_type, "
        "text_length, allowed) values (%s, %s, %s, %s, %s, %s) on conflict do nothing "
        "returning update_id",
        (u.update_id, m.from_.id if m and m.from_ else None, m.chat.id if m else None,
         m.chat.type if m else None, len(m.text) if m and m.text else None, allowed),
    ).fetchone()
    return row is not None


def _send(api: TelegramAPI, conn, chat_id: int, text: str, kind: str,
          update_id: int | None = None, briefing_date=None,
          errors: list[str] | None = None, fixture_id: int | None = None) -> bool:
    """`text` is Telegram HTML: anything taken from data or the AI is already escaped."""
    try:
        api.send_message(chat_id, text)
        ok, err = True, None
    except TelegramError as e:
        ok, err = False, str(e)[:500]
        if errors is not None:
            errors.append(err)
    conn.execute(
        "insert into soren.telegram_sent (chat_id, kind, update_id, briefing_date, text, ok, "
        "error, fixture_id) values (%s, %s, %s, %s, %s, %s, %s, %s)",
        (chat_id, kind, update_id, briefing_date, text, ok, err, fixture_id))
    return ok


def _command(ctx: Context, text: str, user_id: int) -> tuple[str, str]:
    cmd, _, rest = text.strip().partition(" ")
    cmd = cmd.split("@", 1)[0].lower()     # "/today@SorenBot" in group-style syntax
    tz = ctx.settings.timezone
    d = ctx.data
    if cmd in ("/start", "/help"):
        return look.HELP + f"\n\nYour Telegram user id: {user_id}", cmd[1:]
    if cmd == "/today":
        return look.render_today(d(), tz), "today"
    if cmd == "/match":
        if not rest.strip():
            return look.render_pick(d(), tz), "match"
        return _match(d(), rest, tz), "match"
    if re.fullmatch(r"/m\d{1,2}", cmd):
        return look.render_pick_one(d(), int(cmd[2:]), tz), "match"
    if cmd == "/week":
        return look.render_week(d(), tz), "week"
    if cmd == "/record":
        return look.render_record(d(), tz), "record"
    if cmd == "/paper":
        return _paper(ctx, rest, user_id), "paper"
    if cmd == "/papers":
        return paper.render_all(ctx.conn, user_id, tz), "papers"
    if cmd == "/performance":
        return esc(content.render_performance(d())), "performance"
    if cmd == "/status":
        return esc(content.render_status(ctx.health(), d())), "status"
    if cmd == "/sources":
        return esc(content.render_sources(d())), "sources"
    return "I don't know that command.\n\n" + look.HELP, "unknown_command"


def _match(d: dict, query: str, tz) -> str:
    """One team's card, or a plain question back (no guessing between teams)."""
    if not query.strip():
        return "Which team? For example: /match Arsenal"
    teams = content.find_teams(d, query)
    if not teams:
        return esc(f"I don't know a team called \"{query.strip()[:40]}\". Try its full name.")
    if len(teams) > 1:
        return esc("Which one? " + ", ".join(teams))
    return look.render_match(d, teams[0], tz)


def _paper(ctx: Context, rest: str, user_id: int) -> str:
    """/paper alone lists open positions; /paper <team> win|draw <dollars> opens one."""
    tz = ctx.settings.timezone
    if not rest.strip():
        return paper.render_open(ctx.conn, user_id, tz)
    parsed = paper.parse(rest)
    if isinstance(parsed, str):
        return parsed
    query, side, stake = parsed
    teams = content.find_teams(ctx.data(), query)
    if not teams:
        return esc(f"I don't know a team called \"{query.strip()[:40]}\". Try its full name.")
    if len(teams) > 1:
        return esc("Which one? " + ", ".join(teams))
    return paper.open_position(ctx.conn, user_id, teams[0], side, stake,
                               ctx.fetch_book or paper.default_fetch_book,
                               datetime.now(UTC))


def _fallback(ctx: Context, text: str) -> str:
    """No-AI reply to a typed question: pick the closest command by simple keywords."""
    d, tz, low = ctx.data(), ctx.settings.timezone, text.lower()
    teams = content.teams_in_text(d, text)
    if len(teams) == 1:
        return look.render_match(d, teams[0], tz)
    if any(w in low for w in ("week", "roundup", "round-up", "round up", "last 7")):
        return look.render_week(d, tz)
    if any(w in low for w in ("record", "right", "wrong", "called")):
        return look.render_record(d, tz)
    if any(w in low for w in ("accura", "perform", "score card", "scorecard", "how good")):
        return esc(content.render_performance(d))
    if any(w in low for w in ("status", "health", "working", "running", "broken")):
        return esc(content.render_status(ctx.health(), d))
    if any(w in low for w in ("source", "data from", "where does")):
        return esc(content.render_sources(d))
    return look.render_today(d, tz)


def _question(ctx: Context, text: str) -> tuple[str, str]:
    s = ctx.settings
    if s.chat_enabled:
        facts = content.facts_text(ctx.data(), ctx.health(), s.timezone,
                                   ctx.data()["now"])
        a = answer(ctx.conn, s, facts, text[:1000], transport=ctx.llm_transport)
        if a.text:
            return f"{esc(a.text)}\n\n<i>{esc(look.FOOTER)}</i>", "ai"
        note = {"ungrounded": "(The AI's answer could not be checked against Soren's data, "
                              "so here is the plain data instead.)",
                "error": "(The AI service did not answer, so here is the plain data.)"}
        return _fallback(ctx, text) + "\n\n" + esc(note.get(a.reason, AI_OFF_NOTE)), \
            f"fallback_{a.reason}"
    return _fallback(ctx, text) + "\n\n" + esc(AI_OFF_NOTE), "fallback_disabled"


def handle(api: TelegramAPI, ctx: Context, u: Update) -> str:
    """Handle one update; returns how it was handled (never the text)."""
    s, conn = ctx.settings, ctx.conn
    m = u.message
    user = m.from_ if m else None
    private = bool(m and m.chat.type == "private" and user and not user.is_bot)
    allowed = private and user.id in s.allowed_user_ids
    if not _record(conn, u, allowed):
        return "duplicate"
    if not private or not m.text:
        how = "ignored"
    elif not allowed:
        told = conn.execute("select 1 from soren.telegram_sent where chat_id=%s and "
                            "kind='unknown_user' limit 1", (m.chat.id,)).fetchone()
        if not told:
            _send(api, conn, m.chat.id, esc(PRIVATE.format(uid=user.id)), "unknown_user",
                  u.update_id, errors=ctx.send_errors)
        how = "refused"
    else:
        try:
            if m.text.startswith("/"):
                reply, how = _command(ctx, m.text, user.id)
            else:
                reply, how = _question(ctx, m.text)
        except Exception as e:   # never leave the owner without a reply
            reply, how = ("Sorry, something went wrong reading Soren's data. It has been "
                          "logged."), f"error_{type(e).__name__}"
        _send(api, conn, m.chat.id, reply, "reply", u.update_id, errors=ctx.send_errors)
    conn.execute("update soren.telegram_updates set handled_as=%s where update_id=%s",
                 (how, u.update_id))
    return how


def poll(api: TelegramAPI, ctx: Context, listen_seconds: int = 0,
         clock: Callable[[], float] = time.monotonic) -> dict:
    """Fetch and answer new messages. With listen_seconds > 0, keep long-polling until that
    much time has passed, so replies come within seconds while the run lasts."""
    summary: dict[str, int] = {"updates": 0}
    deadline = clock() + listen_seconds
    while True:
        remaining = int(deadline - clock())
        try:
            updates = api.get_updates(_offset(ctx.conn), wait=max(0, min(remaining, 50)))
        except TelegramError as e:
            if e.kind == "api" and "409" in str(e):
                # D-027: the always-on service holds a webhook, so it answers messages
                # and this run only sends alerts. Telegram refuses getUpdates (409) then.
                summary["webhook_active"] = 1
                return _with_errors(summary, ctx)
            if e.kind != "network":
                raise
            # A dropped connection while listening (seen 2026-12-19 07:10) must not lose
            # the run's summary; unanswered messages are fetched again by the next run.
            summary["network_error"] = summary.get("network_error", 0) + 1
            return _with_errors(summary, ctx)
        for u in updates:
            how = handle(api, ctx, u)
            summary["updates"] += 1
            key = how if how.startswith(("ai", "fallback", "refused", "duplicate", "ignored",
                                         "error")) else "command"
            summary[key] = summary.get(key, 0) + 1
            _save_offset(ctx.conn, u.update_id + 1)
            ctx._data = None   # fresh data for the next message
        if clock() >= deadline:
            return _with_errors(summary, ctx)


def _with_errors(summary: dict, ctx: Context) -> dict:
    """A reply that Telegram refused marks the run failed, with Telegram's reason (which
    never contains the token or the message text), so the log says what went wrong."""
    if ctx.send_errors:
        summary["send_errors"] = sorted(set(ctx.send_errors))[:5]
        summary["failed"] = f"{len(ctx.send_errors)} message(s) not delivered"
    return summary


def send_briefings(api: TelegramAPI, ctx: Context, now: datetime,
                   earliest_hour_utc: int = 6) -> dict:
    """Send today's briefing to each allowlisted user, once per UTC day (the database
    refuses a second successful briefing for the same chat and day)."""
    s, conn = ctx.settings, ctx.conn
    if now.hour < earliest_hour_utc:
        return {"skipped": "too_early"}
    today_uk = now.astimezone(content._tz(s.timezone)).date()
    out = {"sent": 0, "already": 0, "not_delivered": 0, "nothing_to_say": 0}
    text = look.render_briefing(ctx.data(), s.timezone, today_uk)
    for uid in sorted(s.allowed_user_ids):
        done = conn.execute(
            "select 1 from soren.telegram_sent where chat_id=%s and kind='briefing' and ok "
            "and briefing_date=%s", (uid, today_uk)).fetchone()
        if done:
            out["already"] += 1
        elif text is None:
            out["nothing_to_say"] += 1
        elif _send(api, conn, uid, text, "briefing", briefing_date=today_uk,
                   errors=ctx.send_errors):
            out["sent"] += 1
        else:
            out["not_delivered"] += 1
    return _with_errors(out, ctx)


PREMATCH_MINUTES = 75     # the poll runs every 10 minutes, so notes arrive 65-75 min before
VERDICT_WITHIN = timedelta(hours=6)   # results recorded since then get a verdict


def send_alerts(api: TelegramAPI, ctx: Context, now: datetime) -> dict:
    """D-025: a note about an hour before each kick-off and a verdict after each match,
    once per chat and match (the database refuses a second successful one)."""
    s, conn = ctx.settings, ctx.conn
    d = ctx.data()
    out = {"prematch": 0, "verdict": 0, "not_delivered": 0}
    todo: list[tuple[str, int, str]] = []
    for fx, by in look._by_fixture(d["upcoming"]):
        minutes = (fx["kickoff_utc"] - now).total_seconds() / 60
        if 0 < minutes <= PREMATCH_MINUTES:
            todo.append(("prematch", fx["id"],
                         look.render_prematch(fx, by, d, s.timezone, round(minutes / 5) * 5)))
    for fx, by in look._by_fixture(d["recent"]):
        if (fx["outcome"] in ("home", "draw", "away") and fx.get("resolved_at")
                and now - fx["resolved_at"] <= VERDICT_WITHIN
                and now - fx["kickoff_utc"] <= timedelta(days=2)):
            todo.append(("verdict", fx["id"], look.render_verdict(fx, by, d, s.timezone)))
    for uid in sorted(s.allowed_user_ids):
        for kind, fid, text in todo:
            done = conn.execute(
                "select 1 from soren.telegram_sent where chat_id=%s and kind=%s and "
                "fixture_id=%s and ok", (uid, kind, fid)).fetchone()
            if done:
                continue
            if _send(api, conn, uid, text, kind, errors=ctx.send_errors, fixture_id=fid):
                out[kind] += 1
            else:
                out["not_delivered"] += 1
    return _with_errors(out, ctx)


__all__ = ["Context", "handle", "poll", "send_alerts", "send_briefings"]

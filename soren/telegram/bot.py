"""Poll Telegram for new messages and answer them; send the daily briefing.

Safety rules (D-017):
* Only private chats with an allowlisted Telegram user id get answers. Anyone else gets a
  single "this bot is private" reply (once per chat, ever) and nothing more.
* Each update is recorded before it is handled, so a repeated poll cannot answer twice.
* The bot only reads from Soren's database; it can never change forecasts or results.
* Message text is never stored or printed; run logs show counts only.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

import httpx
from psycopg.types.json import Jsonb

from soren.reports.live import gather
from soren.telegram import content
from soren.telegram.api import TelegramAPI, TelegramError, Update
from soren.telegram.chat import answer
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
          errors: list[str] | None = None) -> bool:
    try:
        api.send_message(chat_id, text)
        ok, err = True, None
    except TelegramError as e:
        ok, err = False, str(e)[:500]
        if errors is not None:
            errors.append(err)
    conn.execute(
        "insert into soren.telegram_sent (chat_id, kind, update_id, briefing_date, text, ok, "
        "error) values (%s, %s, %s, %s, %s, %s, %s)",
        (chat_id, kind, update_id, briefing_date, text, ok, err))
    return ok


def _command(ctx: Context, text: str, user_id: int) -> tuple[str, str]:
    cmd, _, rest = text.strip().partition(" ")
    cmd = cmd.split("@", 1)[0].lower()     # "/today@SorenBot" in group-style syntax
    tz = ctx.settings.timezone
    if cmd in ("/start", "/help"):
        return content.HELP + f"\n\nYour Telegram user id: {user_id}", cmd[1:]
    if cmd == "/today":
        return content.render_today(ctx.data(), tz), "today"
    if cmd == "/match":
        return content.render_match(ctx.data(), rest, tz), "match"
    if cmd == "/performance":
        return content.render_performance(ctx.data()), "performance"
    if cmd == "/status":
        return content.render_status(ctx.health(), ctx.data()), "status"
    if cmd == "/sources":
        return content.render_sources(ctx.data()), "sources"
    return "I don't know that command.\n\n" + content.HELP, "unknown_command"


def _fallback(ctx: Context, text: str) -> str:
    """No-AI reply to a typed question: pick the closest command by simple keywords."""
    d, tz, low = ctx.data(), ctx.settings.timezone, text.lower()
    teams = content.teams_in_text(d, text)
    if len(teams) == 1:
        return content.render_match(d, teams[0], tz)
    if any(w in low for w in ("accura", "perform", "score card", "scorecard", "how good")):
        return content.render_performance(d)
    if any(w in low for w in ("status", "health", "working", "running", "broken")):
        return content.render_status(ctx.health(), d)
    if any(w in low for w in ("source", "data from", "where does")):
        return content.render_sources(d)
    return content.render_today(d, tz)


def _question(ctx: Context, text: str) -> tuple[str, str]:
    s = ctx.settings
    if s.chat_enabled:
        facts = content.facts_text(ctx.data(), ctx.health(), s.timezone,
                                   ctx.data()["now"])
        a = answer(ctx.conn, s, facts, text[:1000], transport=ctx.llm_transport)
        if a.text:
            return f"{a.text}\n\n{content.DISCLAIMER}", "ai"
        note = {"ungrounded": "(The AI's answer could not be checked against Soren's data, "
                              "so here is the plain data instead.)",
                "error": "(The AI service did not answer, so here is the plain data.)"}
        return _fallback(ctx, text) + "\n\n" + note.get(a.reason, AI_OFF_NOTE), \
            f"fallback_{a.reason}"
    return _fallback(ctx, text) + "\n\n" + AI_OFF_NOTE, "fallback_disabled"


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
            _send(api, conn, m.chat.id, PRIVATE.format(uid=user.id), "unknown_user",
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
        updates = api.get_updates(_offset(ctx.conn), wait=max(0, min(remaining, 50)))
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
    text = content.render_briefing(ctx.data(), s.timezone, today_uk)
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


__all__ = ["Context", "handle", "poll", "send_briefings"]

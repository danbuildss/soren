"""Private Telegram bot (D-017) and capped AI chat (D-019). All HTTP is mocked."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from soren.errors import ConfigError
from soren.live.resolve import resolve
from soren.ops.health import run_health
from soren.reports.live import gather
from soren.telegram import content, look
from soren.telegram.api import TelegramAPI, TelegramError
from soren.telegram.bot import Context, poll, send_briefings
from soren.telegram.chat import ungrounded_numbers
from soren.telegram.settings import BotSettings, parse_user_ids
from tests.test_db_live import SEASON, World, live, models

TOKEN = "123456:SECRET-token-value"
OWNER = 111
STRANGER = 999


def settings(**kw) -> BotSettings:
    base = dict(token=TOKEN, allowed_user_ids=frozenset({OWNER}), briefings_enabled=True,
                timezone="Europe/London", llm_key=None, llm_base_url="https://llm.test",
                llm_model="claude-haiku-5-5", ai_daily_cap_usd=5.0, ai_max_calls_per_day=200,
                price_in_per_mtok=5.0, price_out_per_mtok=25.0)
    base.update(kw)
    return BotSettings(**base)


class FakeTelegram:
    """Serves queued updates through getUpdates and records sendMessage calls."""

    def __init__(self, fail_send=False):
        self.queue, self.sent, self.offsets, self.fail_send = [], [], [], fail_send
        self.next_id = 1000

    def message(self, user_id, text, chat_type="private"):
        self.next_id += 1
        self.queue.append({"update_id": self.next_id, "message": {
            "message_id": self.next_id, "date": 0, "text": text,
            "chat": {"id": user_id, "type": chat_type},
            "from": {"id": user_id, "is_bot": False, "first_name": "x"}}})

    def handler(self, request: httpx.Request):
        assert request.url.path.startswith(f"/bot{TOKEN}/")
        body = json.loads(request.content)
        if request.url.path.endswith("/getUpdates"):
            off = body.get("offset")
            self.offsets.append(off)
            # Like Telegram: everything at or after the offset is served again.
            return httpx.Response(200, json={"ok": True, "result": [
                u for u in self.queue if off is None or u["update_id"] >= off]})
        if request.url.path.endswith("/getMe"):
            return httpx.Response(200, json={"ok": True, "result": {"id": 1, "is_bot": True,
                                                                     "username": "SorenTestBot"}})
        if self.fail_send:
            return httpx.Response(403, json={"ok": False,
                                             "description": "Forbidden: bot was blocked"})
        self.sent.append((body["chat_id"], body["text"]))
        return httpx.Response(200, json={"ok": True, "result": {}})

    def api(self):
        return TelegramAPI(TOKEN, transport=httpx.MockTransport(self.handler))


def ctx_for(c, s=None, llm=None):
    ids = [m.version_id for m in models()]
    return Context(c, s or settings(), "en.1",
                   lambda: run_health(c, "en.1", SEASON, ids), llm_transport=llm)


def llm_reply(text, tokens_in=1200, tokens_out=80, calls=None):
    def handler(request):
        if calls is not None:
            calls.append(json.loads(request.content))
        return httpx.Response(200, json={
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": tokens_in, "output_tokens": tokens_out}})
    return httpx.MockTransport(handler)


# ------------------------------------------------------------------ no database
def test_allowlist_parsing():
    assert parse_user_ids(" 12, 34;56 ,") == {12, 34, 56}
    assert parse_user_ids("") == frozenset()
    with pytest.raises(ConfigError):
        parse_user_ids("12, @dan")


def test_token_never_appears_in_errors():
    def boom(request):
        raise httpx.ConnectError(f"cannot reach {request.url}")
    api = TelegramAPI(TOKEN, transport=httpx.MockTransport(boom))
    with pytest.raises(TelegramError) as e:
        api.get_updates(None)
    assert "SECRET" not in str(e.value) and TOKEN not in repr(e.value)
    assert e.value.__cause__ is None and e.value.__suppress_context__

    api = TelegramAPI(TOKEN, transport=httpx.MockTransport(
        lambda r: httpx.Response(401, json={"ok": False, "description": "Unauthorized"})))
    with pytest.raises(TelegramError) as e:
        api.send_message(1, "hi")
    assert "Unauthorized" in str(e.value) and "SECRET" not in str(e.value)


def test_bot_username_is_read_for_the_log():
    assert FakeTelegram().api().username() == "SorenTestBot"


def test_malformed_update_is_skipped_but_offset_advances():
    api = TelegramAPI(TOKEN, transport=httpx.MockTransport(lambda r: httpx.Response(
        200, json={"ok": True, "result": [{"update_id": 5, "message": {"chat": "bad"}}]})))
    [u] = api.get_updates(None)
    assert u.update_id == 5 and u.message is None


def test_grounding_rejects_numbers_not_in_the_facts():
    facts = "Arsenal v Wolves: home 62%, draw 22%, away 16%. Over 2.5 goals 48%."
    assert ungrounded_numbers("Arsenal have a 62% chance; over 2.5 goals is 48%.", facts,
                              "arsenal?") == set()
    assert ungrounded_numbers("Arsenal have a 70% chance.", facts, "") == {"70"}
    assert ungrounded_numbers("Roughly 84% they avoid defeat.", facts, "") == {"84"}


# ------------------------------------------------------------------ database


@pytest.fixture
def world(aconn):
    w = World(aconn)
    w.f1 = w.fixture(w.teams[0], w.teams[1], w.now + timedelta(days=1))
    w.f2 = w.fixture(w.teams[2], w.teams[3], w.now + timedelta(days=2))
    live(aconn)
    return w


def sent_rows(c, kind=None):
    q = "select * from soren.telegram_sent" + (" where kind=%s" if kind else "") + " order by id"
    return c.execute(q, (kind,) if kind else ()).fetchall()


@pytest.mark.db
def test_commands_answer_owner_from_stored_forecasts(aconn, world):
    tg = FakeTelegram()
    tg.message(OWNER, "/today")
    tg.message(OWNER, "/match Team-A")
    tg.message(OWNER, "/performance")
    tg.message(OWNER, "/status")
    summary = poll(tg.api(), ctx_for(aconn))
    assert summary["updates"] == 4 and summary["command"] == 4
    today, match, perf, status = (t for _, t in tg.sent)
    fc = aconn.execute("select p_home from soren.forecasts where fixture_id=%s and "
                       "model_version_id like 'elo%%'", (world.f1,)).fetchone()
    # /today is one line per match; /match has the full card with the other models
    assert "Team-A" in today and "Team-B" in today and "/match" in today
    assert f"Elo {fc['p_home'] * 100:.0f}/" in match and "<pre>" in match
    assert look.FOOTER in today and "Team-A v Team-B" in match
    assert "No live forecast has been scored yet" in perf
    assert "PROBLEM" in status   # jobs never ran in this test database
    # nothing about the message text is stored
    cols = {r["column_name"] for r in aconn.execute(
        "select column_name from information_schema.columns where table_schema='soren' "
        "and table_name='telegram_updates'").fetchall()}
    assert "text" not in cols


@pytest.mark.db
def test_strangers_and_groups_get_nothing_but_one_notice(aconn, world):
    tg = FakeTelegram()
    tg.message(STRANGER, "/today")
    tg.message(STRANGER, "what about arsenal")
    tg.message(OWNER, "/today", chat_type="group")
    summary = poll(tg.api(), ctx_for(aconn))
    assert summary == {"updates": 3, "refused": 2, "ignored": 1}
    assert len(tg.sent) == 1 and tg.sent[0][0] == STRANGER
    assert "private bot" in tg.sent[0][1] and str(STRANGER) in tg.sent[0][1]
    assert "Team-A" not in tg.sent[0][1]


@pytest.mark.db
def test_each_message_is_answered_once_even_if_polled_again(aconn, world):
    tg = FakeTelegram()
    tg.message(OWNER, "/help")
    poll(tg.api(), ctx_for(aconn))
    # Lost offset (e.g. a crash before saving it): Telegram serves the update again.
    aconn.execute("delete from soren.telegram_state")
    again = poll(tg.api(), ctx_for(aconn))
    assert again == {"updates": 1, "duplicate": 1}
    assert len(tg.sent) == 1 and tg.offsets[-1] is None
    tg.message(OWNER, "/sources")
    poll(tg.api(), ctx_for(aconn))
    assert tg.offsets[-1] == 1002 and len(tg.sent) == 2


@pytest.mark.db
def test_typed_question_without_ai_gets_the_data_reply(aconn, world):
    tg = FakeTelegram()
    tg.message(OWNER, "how is team-c looking this weekend?")
    poll(tg.api(), ctx_for(aconn))
    reply = tg.sent[0][1]
    assert "Team-C v Team-D" in reply and "AI chat is off" in reply
    assert aconn.execute("select count(*) as n from soren.ai_usage").fetchone()["n"] == 0


@pytest.mark.db
def test_ai_answer_is_sent_only_when_its_numbers_are_in_the_facts(aconn, world):
    d = content.next_matches(gather(aconn, "en.1"), "Europe/London")
    elo = d[0][1]["elo"]
    real = f"{elo['p_home'] * 100:.0f}%"
    calls = []
    s = settings(llm_key="bk_test")
    tg = FakeTelegram()
    tg.message(OWNER, "what are team-a's chances?")
    poll(tg.api(), ctx_for(aconn, s, llm_reply(f"Elo gives Team-A {real} at home.",
                                               calls=calls)))
    assert tg.sent[-1][1].startswith(f"Elo gives Team-A {real} at home.")
    assert look.FOOTER in tg.sent[-1][1]
    # what was sent to the AI: facts from the database and the question, nothing else
    assert calls[0]["model"] == "claude-haiku-5-5" and "tools" not in calls[0]
    assert "Team-A v Team-B" in calls[0]["system"]
    assert calls[0]["messages"] == [{"role": "user", "content": "what are team-a's chances?"}]

    tg.message(OWNER, "and team-c?")
    poll(tg.api(), ctx_for(aconn, s, llm_reply("Team-C have a 97.3% chance.")))
    assert "97.3" not in tg.sent[-1][1] and "could not be checked" in tg.sent[-1][1]
    usage = aconn.execute("select * from soren.ai_usage order by id").fetchall()
    assert [u["grounded"] for u in usage] == [True, False]
    # 1200 tokens in at $5/M + 80 out at $25/M
    assert float(usage[0]["est_cost_usd"]) == pytest.approx(0.008)


@pytest.mark.db
def test_daily_cap_and_call_limit_stop_ai_calls(aconn, world):
    calls = []
    aconn.execute("insert into soren.ai_usage (purpose,provider,model,est_cost_usd,ok) "
                  "values ('telegram_chat','bankr','m',4.999,true)")
    tg = FakeTelegram()
    tg.message(OWNER, "team-a?")
    poll(tg.api(), ctx_for(aconn, settings(llm_key="bk_test"), llm_reply("x", calls=calls)))
    assert calls == [] and "daily limit" in tg.sent[-1][1]
    # yesterday's spend does not count towards today
    aconn.execute("update soren.ai_usage set called_at = now() - interval '1 day'")
    tg.message(OWNER, "team-a?")
    poll(tg.api(), ctx_for(aconn, settings(llm_key="bk_test", ai_max_calls_per_day=0),
                           llm_reply("x", calls=calls)))
    assert calls == []
    tg.message(OWNER, "team-a?")
    poll(tg.api(), ctx_for(aconn, settings(llm_key="bk_test"), llm_reply("Hi.", calls=calls)))
    assert len(calls) == 1


@pytest.mark.db
def test_ai_failure_is_logged_and_falls_back(aconn, world):
    tg = FakeTelegram()
    tg.message(OWNER, "team-a?")
    poll(tg.api(), ctx_for(aconn, settings(llm_key="bk_test"),
                           httpx.MockTransport(lambda r: httpx.Response(402))))
    assert "did not answer" in tg.sent[-1][1] and "Team-A v Team-B" in tg.sent[-1][1]
    u = aconn.execute("select * from soren.ai_usage").fetchone()
    assert not u["ok"] and u["error_kind"] == "no_credit" and u["est_cost_usd"] > 0


@pytest.mark.db
def test_briefing_once_per_day_with_results(aconn, world):
    played = world.fixture(world.teams[4], world.teams[5], world.now + timedelta(hours=3))
    live(aconn)
    world.finish(played, 2, 1)
    resolve(aconn, "en.1", log=lambda s: None)
    uk = content._tz("Europe/London")
    day = (world.now + timedelta(days=1)).astimezone(uk).date()
    if (world.now + timedelta(hours=3)).astimezone(uk).date() != day - timedelta(days=1):
        pytest.skip("test started too close to midnight UK time")
    at = datetime(day.year, day.month, day.day, 9, 17, tzinfo=UTC)
    tg = FakeTelegram()
    ctx = ctx_for(aconn, settings(allowed_user_ids=frozenset({OWNER, 222})))
    assert send_briefings(tg.api(), ctx, at.replace(hour=5))["skipped"] == "too_early"
    assert send_briefings(tg.api(), ctx, at)["sent"] == 2
    text = tg.sent[0][1]
    assert "<b>TODAY · " in text and "Team-A" in text and "Team-B" in text
    assert "<b>YESTERDAY</b>" in text and "Team-E 2-1 Team-F" in text
    assert "my favourite won" in text and "<b>Record:</b>" in text
    assert send_briefings(tg.api(), ctx, at + timedelta(hours=3))["already"] == 2
    assert len(tg.sent) == 2
    # a quiet day sends nothing
    quiet = at + timedelta(days=5)
    assert send_briefings(tg.api(), ctx, quiet)["nothing_to_say"] == 2


@pytest.mark.db
def test_failed_briefing_is_retried_later(aconn, world):
    tg = FakeTelegram(fail_send=True)
    ctx = ctx_for(aconn)
    day = aconn.execute("select kickoff_utc from soren.fixtures where id=%s",
                        (world.f1,)).fetchone()["kickoff_utc"].astimezone(UTC)
    at = datetime(day.year, day.month, day.day, 9, 17, tzinfo=UTC)
    if content.render_briefing(ctx.data(), "Europe/London", at.date()) is None:
        pytest.skip("first fixture falls on the UK date boundary")
    out = send_briefings(tg.api(), ctx, at)
    assert out["not_delivered"] == 1 and out["failed"] == "1 message(s) not delivered"
    assert "Forbidden: bot was blocked" in out["send_errors"][0]
    assert "SECRET" not in str(out)
    ctx.send_errors.clear()
    row = sent_rows(aconn, "briefing")[0]
    assert not row["ok"] and "blocked" in row["error"] and "SECRET" not in row["error"]
    tg.fail_send = False
    assert send_briefings(tg.api(), ctx, at + timedelta(hours=3))["sent"] == 1


@pytest.mark.db
def test_health_checks_the_bot_only_once_it_has_run(aconn, world):
    ids = [m.version_id for m in models()]
    assert "telegram bot" not in {c.name for c in run_health(aconn, "en.1", SEASON, ids)}
    aconn.execute("insert into soren.agent_runs (job,trigger,status,started_at,finished_at) "
                  "values ('telegram_poll','test','succeeded',now()-interval '5 hours',"
                  "now()-interval '5 hours')")
    h = {c.name: c for c in run_health(aconn, "en.1", SEASON, ids)}
    assert not h["telegram bot"].ok
    aconn.execute("insert into soren.agent_runs (job,trigger,status,started_at,finished_at) "
                  "values ('telegram_poll','test','succeeded',now()-interval '10 minutes',"
                  "now()-interval '10 minutes')")
    h = {c.name: c for c in run_health(aconn, "en.1", SEASON, ids)}
    assert h["telegram bot"].ok


@pytest.mark.db
def test_undelivered_reply_fails_the_run_with_telegrams_reason(aconn, world):
    tg = FakeTelegram(fail_send=True)
    tg.message(OWNER, "/today")
    out = poll(tg.api(), ctx_for(aconn))
    assert out["failed"] == "1 message(s) not delivered"
    assert out["send_errors"] == ["telegram api: sendMessage refused (HTTP 403): "
                                  "Forbidden: bot was blocked"]
    assert "Team-A" not in str(out) and "SECRET" not in str(out)


# ------------------------------------------------------------------ D-025 look and alerts


def _row(p, fam, **kw):
    return {"family": fam, "abstained": False, "p_home": p[0], "p_draw": p[1],
            "p_away": p[2], "markets": kw.get("markets"), "p_actual": kw.get("p_actual")}


def test_match_card_escapes_names_and_shows_market_as_measurement():
    fx = {"id": 7, "home": "Brighton & Hove Albion", "away": "Spurs <b>",
          "kickoff_utc": datetime(2026, 12, 14, 20, tzinfo=UTC)}
    by = {"dixon-coles": _row((0.51, 0.29, 0.20), "dixon-coles",
                              markets={"exp_goals": [1.5, 0.8], "over_2_5": 0.41,
                                       "btts": 0.45}),
          "elo": _row((0.47, 0.28, 0.26), "elo"),
          "league-frequency": _row((0.42, 0.26, 0.32), "league-frequency")}
    d = {"polymarket": {7: {"home": 0.205, "draw": 0.265, "away": 0.535,
                            "seen_at": datetime(2026, 12, 14, 17, tzinfo=UTC)}}}
    text = "\n".join(look.match_card(fx, by, d, "Europe/London"))
    assert "Brighton &amp; Hove Albion" in text and "Spurs &lt;b&gt;" in text
    assert "█████░░░░░  51%" in text and "xG 1.5–0.8" in text
    assert "Models disagree on Spurs &lt;b&gt;: 20% to 32%" in text
    assert "Elo 47/28/26" not in text        # other models only on /match (detail)
    detail = "\n".join(look.match_card(fx, by, d, "Europe/London", detail=True))
    assert "Elo 47/28/26" in detail and "Baseline 42/26/32" in detail
    assert "<b>Polymarket</b> 20% · 26% · 54%" in text and "(Mon 17:00)" in text
    assert "differ from the market by up to 34 points" in text
    assert "more accurate than me" in text
    for bad in ("bet on", "value", "back "):   # no tips (D-025)
        assert bad not in text.lower()


def test_long_messages_are_split_at_blank_lines():
    from soren.telegram.api import split

    blocks = [f"<b>block {i}</b>\n" + "x" * 900 for i in range(10)]
    parts = split("\n\n".join(blocks))
    assert len(parts) > 1 and all(len(p) <= 4000 for p in parts)
    assert all(p.count("<b>") == p.count("</b>") for p in parts)
    assert "\n\n".join(parts) == "\n\n".join(blocks)


@pytest.mark.db
def test_prematch_note_and_verdict_are_sent_once(aconn, world):
    from soren.telegram.bot import send_alerts

    played = world.fixture(world.teams[4], world.teams[5], world.now + timedelta(hours=3))
    live(aconn)
    tg = FakeTelegram()
    ctx = ctx_for(aconn)
    out = send_alerts(tg.api(), ctx, world.now + timedelta(hours=3) - timedelta(minutes=70))
    assert out["prematch"] == 1 and out["verdict"] == 0
    assert "Kick-off in about 70 minutes" in tg.sent[0][1]
    assert "Line-ups and team news are not in my numbers" in tg.sent[0][1]
    ctx._data = None
    assert send_alerts(tg.api(), ctx, world.now + timedelta(hours=2, minutes=55))[
        "prematch"] == 0                                   # once per match
    world.finish(played, 2, 1)
    resolve(aconn, "en.1", log=lambda s: None)
    ctx._data = None
    out = send_alerts(tg.api(), ctx, world.now + timedelta(hours=5))
    assert out["verdict"] == 1
    v = tg.sent[-1][1]
    assert "Full time" in v and "Team-E 2-1 Team-F" in v and ("✅" in v or "❌" in v)
    ctx._data = None
    assert send_alerts(tg.api(), ctx, world.now + timedelta(hours=5, minutes=10))[
        "verdict"] == 0
    rows = aconn.execute("select kind, fixture_id from soren.telegram_sent "
                         "order by id").fetchall()
    assert [(r["kind"], r["fixture_id"]) for r in rows] == [("prematch", played),
                                                            ("verdict", played)]


# ------------------------------------------------------------------ D-026 soul, take, week


def test_soul_files_are_loaded_into_the_ai_instructions_with_the_rules():
    from soren.telegram import chat

    assert "I am Soren" in chat.SYSTEM and "Verdict first" in chat.SYSTEM
    # the rules come first and are repeated last, so they win over the character
    assert chat.SYSTEM.startswith(chat.RULES) and chat.SYSTEM.endswith(chat.RULES)
    assert "Never give betting" in chat.RULES


def _fx(i, home, away, ko, hg=None, ag=None, outcome=None):
    return {"id": i, "home": home, "away": away, "kickoff_utc": ko, "home_goals": hg,
            "away_goals": ag, "outcome": outcome}


def test_take_words_the_numbers_without_adding_any():
    ko = datetime(2026, 12, 20, 15, tzinfo=UTC)
    fx = _fx(1, "Arsenal", "Chelsea", ko)
    by = {"dixon-coles": _row((0.62, 0.22, 0.16), "dixon-coles"),
          "elo": _row((0.60, 0.23, 0.17), "elo")}
    assert look.take(fx, by) == "Arsenal clear favourites. Models agree."
    pm = {"home": 0.70, "draw": 0.18, "away": 0.12}
    assert look.take(fx, by, pm).endswith("Polymarket a bit keener.")
    by = {"dixon-coles": _row((0.36, 0.38, 0.26), "dixon-coles"),
          "elo": _row((0.50, 0.25, 0.25), "elo")}
    t = look.take(fx, by, {"home": 0.30, "draw": 0.30, "away": 0.40})
    assert t == ("Tight: a draw is the likeliest single result. Models split. "
                 "Polymarket favours Chelsea.")
    assert not any(ch.isdigit() for ch in t)
    card = "\n".join(look.match_card(fx, by, {}, "Europe/London"))
    assert "<i>Tight:" in card and "Models disagree on" in card


def test_week_roundup_best_call_worst_miss_and_market():
    now = datetime(2026, 12, 15, 9, tzinfo=UTC)
    rows = []

    def add(i, home, away, days_ago, p, outcome, hg, ag, p_actual):
        fx = _fx(i, home, away, now - timedelta(days=days_ago), hg, ag, outcome)
        rows.append(fx | _row(p, "dixon-coles", p_actual=p_actual))

    add(1, "Hull", "Spurs", 0.5, (0.30, 0.25, 0.45), "away", 0, 2, 0.45)
    add(2, "Liverpool", "Leeds", 2, (0.71, 0.18, 0.11), "home", 3, 0, 0.71)
    add(3, "Brighton", "Fulham", 3, (0.58, 0.24, 0.18), "away", 0, 1, 0.18)
    add(4, "Old", "Match", 9, (0.50, 0.25, 0.25), "home", 1, 0, 0.50)   # outside 7 days
    d = {"now": now, "recent": rows,
         "polymarket": {1: {"home": 0.25, "draw": 0.25, "away": 0.50},
                        3: {"home": 0.50, "draw": 0.25, "away": 0.25}}}
    w = look.week(d, now)
    assert len(w["calls"]) == 3 and w["right"] == 2
    assert w["best"][0]["id"] == 2 and w["worst"][0]["id"] == 3
    assert (w["priced"], w["pm_right"], w["soren_right_priced"]) == (2, 1, 1)
    text = look.render_week(d, "Europe/London")
    assert "My favourite won 2 of 3 (67%)" in text
    assert "<b>Best call:</b> Liverpool 3-0 Leeds. I gave that result 71%." in text
    assert "<b>Worst miss:</b> Brighton 0-1 Fulham. I gave that result 18%." in text
    assert "On the 2 matches Polymarket priced, its favourite won 1 and mine won 1." in text
    assert "<b>Current run:</b> 2 right in a row." in text and "Old 1-0 Match" not in text
    assert look.plain("<b>A &amp; B</b>") == "A & B"


@pytest.mark.db
def test_week_command_and_typed_roundup_question(aconn, world):
    tg = FakeTelegram()
    tg.message(OWNER, "/week")
    tg.message(OWNER, "give me a roundup of last week")
    poll(tg.api(), ctx_for(aconn))
    week_cmd, typed = (t for _, t in tg.sent)
    assert "Last 7 days" in week_cmd and "Last 7 days" in typed
    assert "No match with a forecast was resolved" in week_cmd
    # the AI's facts carry the same roundup as plain text, so it can quote it
    from soren.telegram import content
    ctx = ctx_for(aconn)
    facts = content.facts_text(ctx.data(), ctx.health(), "Europe/London", ctx.data()["now"])
    assert "LAST 7 DAYS ROUNDUP" in facts and "No match with a forecast" in facts


def test_list_lines_show_the_favourite_and_the_surest_and_most_open_matches():
    ko = datetime(2026, 12, 20, 15, tzinfo=UTC)
    city = _fx(1, "Man City", "Burnley", ko)
    draw = _fx(2, "Everton", "Wolves", ko)
    by_city = {"dixon-coles": _row((0.74, 0.16, 0.10), "dixon-coles")}
    by_draw = {"dixon-coles": _row((0.30, 0.36, 0.34), "dixon-coles")}
    assert look.teaser(city, by_city, "UTC") == "15:00 · <b>Man City 74%</b> v Burnley 🔥"
    assert look.teaser(draw, by_draw, "UTC") == "15:00 · Everton v Wolves · <b>Draw 36%</b>"
    picks = look._picks([(city, by_city), (draw, by_draw)])
    assert picks == ["<b>Surest:</b> <b>Man City 74%</b> v Burnley",
                     "<b>Most open:</b> Everton v Wolves, no result above 36%"]
    assert look.bar(0.52) == "█████░░░░░"


def test_poll_workflow_passes_the_alert_switch():
    """Pre-match notes and verdicts (D-025) run inside telegram-poll; without the
    TELEGRAM_ENABLED variable there they were never sent (found 2026-12-18)."""
    from pathlib import Path

    wf = (Path(__file__).parents[1] / ".github/workflows/telegram-poll.yml").read_text()
    step = wf[wf.index("- name: Answer messages"):]
    assert "TELEGRAM_ENABLED: ${{ vars.TELEGRAM_ENABLED }}" in step


# ------------------------------------------------------------------ /match made easier (2026-12-19)


def test_nicknames_from_the_team_registry_find_the_club():
    from soren.telegram import content

    d = {"upcoming": [{"home": "Manchester City", "away": "Hull City"},
                      {"home": "Liverpool", "away": "Tottenham Hotspur"},
                      {"home": "Arsenal", "away": "Manchester United"}], "recent": []}
    assert content.find_teams(d, "Man City") == ["Manchester City"]
    assert content.find_teams(d, "spurs") == ["Tottenham Hotspur"]
    assert content.find_teams(d, "Man Utd") == ["Manchester United"]
    assert content.find_teams(d, "city") == ["Hull City", "Manchester City"]   # asks
    assert content.teams_in_text(d, "how do spurs look?") == ["Tottenham Hotspur"]


@pytest.mark.db
def test_match_alone_lists_matches_and_shortcut_opens_one(aconn, world):
    tg = FakeTelegram()
    tg.message(OWNER, "/match")
    tg.message(OWNER, "/m1")
    tg.message(OWNER, "/m99")
    poll(tg.api(), ctx_for(aconn))
    pick, one, missing = (t for _, t in tg.sent)
    assert "Pick a match" in pick and "/m1  Team-A v Team-B" in pick and "/m2" in pick
    assert "Team-A v Team-B" in one and "<pre>" in one
    assert "no longer in the list" in missing


@pytest.mark.db
def test_dropped_connection_while_listening_keeps_the_summary(aconn, world):
    tg = FakeTelegram()
    tg.message(OWNER, "/today")
    calls = {"n": 0}

    def flaky(request):
        if request.url.path.endswith("/getUpdates"):
            calls["n"] += 1
            if calls["n"] == 2:
                raise httpx.RemoteProtocolError("server disconnected")
        return tg.handler(request)

    api = TelegramAPI(TOKEN, transport=httpx.MockTransport(flaky))
    ticks = iter([0, 0, 0, 0, 999, 999])
    out = poll(api, ctx_for(aconn), listen_seconds=100, clock=lambda: next(ticks))
    assert out["updates"] == 1 and out["network_error"] == 1 and len(tg.sent) == 1


# --- D-027: always-on bot (webhook) -----------------------------------------------------

def _post(port, body: bytes, secret: str | None, path="/telegram"):
    import urllib.error
    import urllib.request
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method="POST")
    if secret is not None:
        req.add_header("X-Telegram-Bot-Api-Secret-Token", secret)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def _server(answer):
    from soren.telegram.server import BotServer
    srv = BotServer("s" * 32, answer, host="127.0.0.1", port=0)
    srv.start()
    return srv


def test_webhook_server_checks_secret_and_validates():
    import urllib.request
    got = []
    srv = _server(lambda u: got.append(u.update_id) or "ok")
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.port}/health", timeout=5) as r:
            assert r.status == 200 and r.read() == b"ok"
        upd = {"update_id": 7, "message": {"message_id": 1, "date": 0, "text": "/today",
                                            "chat": {"id": 5, "type": "private"}}}
        body = json.dumps(upd).encode()
        assert _post(srv.port, body, None) == 403
        assert _post(srv.port, body, "wrong" * 7) == 403
        assert _post(srv.port, body, "s" * 32, path="/other") == 404
        assert _post(srv.port, b"not json", "s" * 32) == 400
        assert _post(srv.port, body, "s" * 32) == 200
        srv.wait_idle()
        assert got == [7] and srv.counts["rejected"] == 2
    finally:
        srv.stop()


def test_webhook_server_survives_errors():
    def boom(u):
        raise RuntimeError("private text must not be logged")
    srv = _server(boom)
    try:
        upd = {"update_id": 8, "message": {"message_id": 1, "date": 0, "text": "hi",
                                            "chat": {"id": 5, "type": "private"}}}
        assert _post(srv.port, json.dumps(upd).encode(), "s" * 32) == 200
        srv.wait_idle()
        assert srv.counts["errors"] == 1
    finally:
        srv.stop()


def test_webhook_secret_must_be_long():
    from soren.telegram.server import BotServer
    with pytest.raises(ValueError):
        BotServer("short", lambda u: "", host="127.0.0.1", port=0)


def test_webhook_update_answered_once(aconn, world):
    from soren.telegram.api import Update
    fake = FakeTelegram()
    api = fake.api()
    ctx = ctx_for(aconn)
    from soren.telegram.bot import handle
    srv = _server(lambda u: handle(api, ctx, u))
    try:
        fake.message(OWNER, "/help")
        body = json.dumps(fake.queue[-1]).encode()
        assert Update.model_validate(fake.queue[-1]).update_id == fake.next_id
        assert _post(srv.port, body, "s" * 32) == 200
        assert _post(srv.port, body, "s" * 32) == 200   # Telegram retry: not answered twice
        srv.wait_idle()
        assert len(fake.sent) == 1 and fake.sent[0][0] == OWNER
    finally:
        srv.stop()


def test_poll_steps_aside_when_webhook_active(aconn, world):
    def handler(request):
        if request.url.path.endswith("/getUpdates"):
            return httpx.Response(409, json={"ok": False, "description":
                "Conflict: can't use getUpdates method while webhook is active"})
        return httpx.Response(200, json={"ok": True, "result": {}})
    api = TelegramAPI(TOKEN, transport=httpx.MockTransport(handler))
    out = poll(api, ctx_for(aconn), listen_seconds=480)
    assert out["webhook_active"] == 1 and out["updates"] == 0


def test_render_blueprint_keeps_secrets_out():
    from pathlib import Path
    text = (Path(__file__).parents[1] / "render.yaml").read_text()
    assert "soren telegram serve" in text and "plan: free" in text
    # config/ is read from the repository folder, so the install must be editable
    assert "pip install -e " in text
    for key in ("TELEGRAM_BOT_TOKEN", "DATABASE_URL", "BANKR_LLM_KEY",
                "TELEGRAM_ALLOWED_USER_IDS"):
        line_after = text.split(f"key: {key}", 1)[1].splitlines()[1]
        assert "sync: false" in line_after


def test_webhook_token_is_telegram_safe():
    from soren.telegram.server import TOKEN_OK, webhook_token
    t = webhook_token("a+b/c=d" * 6)   # Render-style value with characters Telegram refuses
    assert TOKEN_OK.fullmatch(t) and len(t) == 64
    assert t == webhook_token("a+b/c=d" * 6) != webhook_token("other-secret-value-123")

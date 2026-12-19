"""Always-on Telegram bot (D-027): Telegram pushes each message here (a "webhook") and
Soren replies within seconds, instead of the 10-minute GitHub polling job.

* Standard library HTTP server, no new dependency. Two routes only:
  ``POST /telegram`` (Telegram's updates) and ``GET /health`` (keep-awake ping, says "ok").
* Every update must carry Telegram's secret header (``X-Telegram-Bot-Api-Secret-Token``),
  set by us when the webhook is registered; anything else gets 403 and is not read.
* The update is answered by the same code as polling (``bot.handle``): same allowlist,
  same commands, same AI limits. Duplicates (Telegram retries) are ignored by the
  database, so a message is never answered twice.
* Updates are answered one at a time, in order, on a worker thread, after Telegram has
  been told "200 OK" (so a slow AI answer never makes Telegram resend the message).
* Nothing about a message is logged: only counts and error types.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import queue
import re
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pydantic import ValidationError

from soren.telegram.api import TelegramAPI, Update

MAX_BODY = 1_000_000          # Telegram updates are a few KB
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"
PATH = "/telegram"


def webhook_token(secret: str) -> str:
    """Telegram accepts only A-Z, a-z, 0-9, _ and - in the secret header, but Render's
    generated values contain other characters (seen 2026-12-19: "illegal characters").
    The header carries a fixed hash of the secret instead: 64 hex characters."""
    return hashlib.sha256(secret.encode()).hexdigest()


TOKEN_OK = re.compile(r"[A-Za-z0-9_-]{1,256}")


class BotServer:
    """`answer(update)` does the work (connect, build the context, bot.handle)."""

    def __init__(self, secret: str, answer: Callable[[Update], str],
                 host: str = "0.0.0.0", port: int = 8080):
        if len(secret) < 16:
            raise ValueError("TELEGRAM_WEBHOOK_SECRET must be at least 16 characters")
        self.secret = secret
        self.answer = answer
        self.counts = {"received": 0, "rejected": 0, "answered": 0, "errors": 0}
        self._queue: queue.Queue[Update | None] = queue.Queue()
        self._worker = threading.Thread(target=self._work, daemon=True)
        self.httpd = ThreadingHTTPServer((host, port), self._handler())

    @property
    def port(self) -> int:
        return self.httpd.server_address[1]

    def _work(self) -> None:
        while True:
            u = self._queue.get()
            if u is None:
                return
            try:
                self.answer(u)
                self.counts["answered"] += 1
            except Exception as e:   # keep serving; log the type only, never the text
                self.counts["errors"] += 1
                print(f"error answering an update: {type(e).__name__}", flush=True)
            finally:
                self._queue.task_done()

    def wait_idle(self) -> None:
        self._queue.join()

    def start(self) -> threading.Thread:
        self._worker.start()
        t = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self._queue.put(None)

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):   # default logging prints paths and IPs
                pass

            def _reply(self, code: int, body: bytes = b"") -> None:
                self.send_response(code)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path in ("/health", "/"):
                    return self._reply(200, b"ok")
                self._reply(404)

            def do_HEAD(self):
                self._reply(200 if self.path in ("/health", "/") else 404)

            def do_POST(self):
                if self.path != PATH:
                    return self._reply(404)
                given = self.headers.get(SECRET_HEADER, "")
                if not hmac.compare_digest(given.encode(), server.secret.encode()):
                    server.counts["rejected"] += 1
                    return self._reply(403)
                try:
                    n = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    return self._reply(400)
                if not 0 < n <= MAX_BODY:
                    return self._reply(413 if n > MAX_BODY else 400)
                try:
                    u = Update.model_validate(json.loads(self.rfile.read(n)))
                except (ValueError, ValidationError):
                    return self._reply(400)
                server.counts["received"] += 1
                server._queue.put(u)   # queued before "200 OK", so nothing is dropped
                self._reply(200)

        return Handler


def serve(competition: str = "en.1") -> int:   # pragma: no cover - wiring, run on Render
    """Entry point for ``soren telegram serve`` on the hosting service."""
    from soren.cli import _default_models, current_season
    from soren.config import get_settings
    from soren.db.connection import connect
    from soren.ops.health import run_health
    from soren.telegram.bot import Context, handle
    from soren.telegram.settings import bot_settings

    s = bot_settings()
    if not s.token:
        print("TELEGRAM_BOT_TOKEN is not set", flush=True)
        return 1
    if not s.allowed_user_ids:
        print("warning: TELEGRAM_ALLOWED_USER_IDS is empty, so nobody gets answers", flush=True)
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    public = (os.environ.get("SOREN_PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL")
              or "").rstrip("/")
    db = get_settings().require_db()
    api = TelegramAPI(s.token or "")
    model_ids = [m.version_id for m in _default_models()]

    def answer(u: Update) -> str:
        with connect(db, autocommit=True) as conn:
            ctx = Context(conn, s, competition,
                          lambda: run_health(conn, competition, current_season(), model_ids))
            return handle(api, ctx, u)

    try:   # check the database login before taking messages from the polling job
        with connect(db, autocommit=True) as conn:
            conn.execute("select 1")
    except Exception as e:
        print(f"database check failed ({type(e).__name__}): check DATABASE_URL; "
              "webhook not set, the polling job keeps answering", flush=True)
        return 1
    if len(secret) < 16:
        print("TELEGRAM_WEBHOOK_SECRET must be at least 16 characters", flush=True)
        return 1
    token = webhook_token(secret)
    srv = BotServer(token, answer, port=int(os.environ.get("PORT", "8080")))
    t = srv.start()
    if public:
        api.set_webhook(f"{public}{PATH}", token)
        print(f"webhook set for @{api.username()} (always-on mode, D-027)", flush=True)
    else:
        print("no public URL: webhook not set (polling mode continues)", flush=True)
    print(f"listening on port {srv.port}", flush=True)
    t.join()
    return 0

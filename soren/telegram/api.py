"""Minimal Telegram Bot API client: getUpdates and sendMessage only.

The bot token is part of every Bot API URL, so errors are rebuilt here without the URL:
nothing that reaches a log, an exception message or the database can contain the token.
Every payload Telegram sends is validated before use.
"""

from __future__ import annotations

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

API = "https://api.telegram.org"
MAX_TEXT = 4000   # Telegram's limit is 4096 characters


class TelegramError(Exception):
    def __init__(self, kind: str, detail: str):
        super().__init__(f"telegram {kind}: {detail}")
        self.kind = kind


class _Loose(BaseModel):
    model_config = ConfigDict(extra="ignore")


class User(_Loose):
    id: int
    is_bot: bool = False


class Chat(_Loose):
    id: int
    type: str


class Message(_Loose):
    message_id: int
    chat: Chat
    from_: User | None = Field(default=None, alias="from")
    text: str | None = None


class Update(_Loose):
    update_id: int
    message: Message | None = None


def clip(text: str, limit: int = MAX_TEXT) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class TelegramAPI:
    def __init__(self, token: str, transport: httpx.BaseTransport | None = None,
                 timeout: float = 20.0):
        if not token or ":" not in token:
            raise TelegramError("config", "TELEGRAM_BOT_TOKEN is missing or malformed")
        self._token = token
        self._client = httpx.Client(base_url=API, timeout=timeout, transport=transport)

    def close(self) -> None:
        self._client.close()

    def _call(self, method: str, payload: dict, timeout: float | None = None) -> object:
        try:
            r = self._client.post(f"/bot{self._token}/{method}", json=payload,
                                  timeout=timeout or httpx.USE_CLIENT_DEFAULT)
        except httpx.HTTPError as e:   # message may contain the URL: never pass it on
            raise TelegramError("network", f"{method} failed ({type(e).__name__})") from None
        try:
            body = r.json()
        except ValueError:
            raise TelegramError("http", f"{method} returned HTTP {r.status_code}, not JSON") \
                from None
        if not isinstance(body, dict) or not body.get("ok"):
            desc = body.get("description", "") if isinstance(body, dict) else ""
            raise TelegramError("api", f"{method} refused (HTTP {r.status_code}): "
                                       f"{str(desc)[:200]}")
        return body.get("result")

    def get_updates(self, offset: int | None, wait: int = 0) -> list[Update]:
        """`wait` > 0 long-polls: Telegram holds the request until a message arrives."""
        payload: dict = {"timeout": wait, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        result = self._call("getUpdates", payload, timeout=wait + 15 if wait else None)
        if not isinstance(result, list):
            raise TelegramError("payload", "getUpdates result is not a list")
        updates = []
        for item in result:
            try:
                updates.append(Update.model_validate(item))
            except ValidationError:
                # Keep the id so the offset still moves past a malformed update.
                uid = item.get("update_id") if isinstance(item, dict) else None
                if isinstance(uid, int):
                    updates.append(Update(update_id=uid))
        return updates

    def username(self) -> str:
        result = self._call("getMe", {})
        name = result.get("username") if isinstance(result, dict) else None
        return str(name) if name else "unknown"

    # --- webhook mode (D-027): Telegram pushes each message to the always-on service ---
    def set_webhook(self, url: str, secret: str) -> None:
        self._call("setWebhook", {"url": url, "secret_token": secret,
                                  "allowed_updates": ["message"], "max_connections": 5})

    def delete_webhook(self) -> None:
        self._call("deleteWebhook", {"drop_pending_updates": False})

    def webhook_url(self) -> str:
        """The URL Telegram pushes to, or '' when the bot is in polling mode."""
        info = self._call("getWebhookInfo", {})
        return str(info.get("url") or "") if isinstance(info, dict) else ""

    def send_message(self, chat_id: int, text: str) -> None:
        """Send Telegram-HTML text (D-025). Long texts go as several messages, split at
        blank lines so no formatting tag is cut in half."""
        for part in split(text):
            self._call("sendMessage", {"chat_id": chat_id, "text": part,
                                       "parse_mode": "HTML",
                                       "disable_web_page_preview": True})


def split(text: str, limit: int = MAX_TEXT) -> list[str]:
    parts: list[str] = []
    cur = ""
    for block in text.split("\n\n"):
        cand = f"{cur}\n\n{block}" if cur else block
        if len(cand) <= limit:
            cur = cand
            continue
        if cur:
            parts.append(cur)
        # a single block longer than the limit: cut at line ends
        while len(block) > limit:
            cut = block.rfind("\n", 0, limit)
            cut = cut if cut > 0 else limit
            parts.append(block[:cut])
            block = block[cut:].lstrip("\n")
        cur = block
    if cur:
        parts.append(cur)
    return parts or [""]

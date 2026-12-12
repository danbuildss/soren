"""Bot settings from the environment (GitHub Secrets / variables). Never logged."""

from __future__ import annotations

import os
from dataclasses import dataclass

from soren.errors import ConfigError


def _float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    try:
        v = float(raw)
    except ValueError as e:
        raise ConfigError(f"{name} must be a number") from e
    if v < 0:
        raise ConfigError(f"{name} must not be negative")
    return v


def parse_user_ids(raw: str | None) -> frozenset[int]:
    """'123, 456' -> {123, 456}. Anything that is not a whole number is an error."""
    ids = set()
    for part in (raw or "").replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if not part.lstrip("-").isdigit():
            raise ConfigError("TELEGRAM_ALLOWED_USER_IDS must be numbers separated by commas")
        ids.add(int(part))
    return frozenset(ids)


@dataclass(frozen=True)
class BotSettings:
    token: str | None
    allowed_user_ids: frozenset[int]
    briefings_enabled: bool
    timezone: str
    # D-019: Bankr LLM gateway (Anthropic-compatible). Empty key -> no AI chat.
    llm_key: str | None
    llm_base_url: str
    llm_model: str
    ai_daily_cap_usd: float
    ai_max_calls_per_day: int
    # Deliberately high per-million-token prices, so the estimated spend is an upper bound
    # for a small model. If a bigger model is configured, raise these to its real prices.
    price_in_per_mtok: float
    price_out_per_mtok: float

    @property
    def chat_enabled(self) -> bool:
        return bool(self.llm_key) and self.ai_daily_cap_usd > 0


def bot_settings() -> BotSettings:
    return BotSettings(
        token=os.environ.get("TELEGRAM_BOT_TOKEN") or None,
        allowed_user_ids=parse_user_ids(os.environ.get("TELEGRAM_ALLOWED_USER_IDS")),
        briefings_enabled=os.environ.get("TELEGRAM_ENABLED", "").strip() == "1",
        timezone=os.environ.get("SOREN_DISPLAY_TZ") or "Europe/London",
        llm_key=os.environ.get("BANKR_LLM_KEY") or None,
        llm_base_url=os.environ.get("SOREN_LLM_BASE_URL") or "https://llm.bankr.bot",
        llm_model=os.environ.get("SOREN_CHAT_MODEL") or "claude-haiku-5-5",
        ai_daily_cap_usd=_float("SOREN_AI_DAILY_CAP_USD", 5.0),
        ai_max_calls_per_day=int(_float("SOREN_AI_MAX_CALLS_PER_DAY", 200)),
        price_in_per_mtok=_float("SOREN_AI_PRICE_IN_PER_MTOK", 5.0),
        price_out_per_mtok=_float("SOREN_AI_PRICE_OUT_PER_MTOK", 25.0),
    )

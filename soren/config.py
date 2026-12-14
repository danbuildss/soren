"""Runtime settings (from environment) and static configuration (from config/*.toml)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from soren.errors import ConfigError

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("SOREN_CONFIG_DIR", ROOT / "config"))


class Competition(BaseModel):
    code: str
    name: str
    country: str
    kind: str = Field(pattern="^(league)$")  # cups need a different fixture identity; not yet
    timezone: str
    enabled: bool = False
    history_from: str = Field(pattern=r"^\d{4}-\d{2}$")
    providers: dict[str, str | int] = {}

    @field_validator("history_from")
    @classmethod
    def _season_consistent(cls, v: str) -> str:
        y0, y1 = int(v[:4]), int(v[5:])
        if (y0 + 1) % 100 != y1:
            raise ValueError(f"season {v} is not of the form YYYY-YY with consecutive years")
        return v


def load_competitions(config_dir: Path | None = None) -> dict[str, Competition]:
    path = (config_dir or CONFIG_DIR) / "competitions.toml"
    try:
        raw = tomllib.loads(path.read_text())
    except FileNotFoundError as e:
        raise ConfigError(f"missing {path}") from e
    return {
        code: Competition(code=code, **body) for code, body in raw.get("competitions", {}).items()
    }


def get_competition(code: str, config_dir: Path | None = None) -> Competition:
    comps = load_competitions(config_dir)
    if code not in comps:
        raise ConfigError(f"competition {code!r} is not configured in competitions.toml")
    return comps[code]


@dataclass(frozen=True)
class Settings:
    database_url: str | None
    api_football_key: str | None
    football_data_org_token: str | None
    budgets: dict[str, int]
    cache_dir: Path

    def require_db(self) -> str:
        if not self.database_url:
            raise ConfigError("DATABASE_URL is not set")
        return self.database_url


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    try:
        return int(raw)
    except ValueError as e:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from e


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL") or None,
        api_football_key=os.environ.get("API_FOOTBALL_KEY") or None,
        football_data_org_token=os.environ.get("FOOTBALL_DATA_ORG_TOKEN") or None,
        budgets={
            "api_football": _int_env("API_FOOTBALL_DAILY_BUDGET", 90),
            "football_data_org": _int_env("FOOTBALL_DATA_ORG_DAILY_BUDGET", 200),
            "openfootball": _int_env("OPENFOOTBALL_DAILY_BUDGET", 200),
            # 40: up to 8 confirmations a day (D-018) plus a one-off load of past
            # seasons' odds (D-016, one file per season, skipped once stored).
            "football_data_uk": _int_env("FOOTBALL_DATA_UK_DAILY_BUDGET", 40),
            # D-016 odds files (17 seasons once, then the current season): separate budget.
            "football_data_uk_odds": _int_env("FOOTBALL_DATA_UK_ODDS_DAILY_BUDGET", 60),
            "fpl": _int_env("FPL_DAILY_BUDGET", 100),
            # D-023: read-only public prices; a probe uses at most 15 requests.
            "polymarket": _int_env("POLYMARKET_DAILY_BUDGET", 500),
            # D-024: one-off read-back of past prices, about 12 requests per match.
            "polymarket_history": _int_env("POLYMARKET_HISTORY_DAILY_BUDGET", 8000),
        },
        cache_dir=Path(os.environ.get("SOREN_CACHE_DIR", ROOT / "data" / "cache")),
    )

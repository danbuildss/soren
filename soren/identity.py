"""Canonical team identities and explicit provider mappings.

Soren's team ids (e.g. ``manchester-united``) are permanent. Every provider name or id
must map to exactly one canonical id through an explicit alias in
``config/teams/<competition>.toml``. Unknown names raise :class:`UnknownTeamError`;
there is deliberately no fuzzy matching.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from soren.config import CONFIG_DIR
from soren.errors import ConfigError, UnknownTeamError

TEAM_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


@dataclass(frozen=True)
class Team:
    id: str
    name: str
    providers: dict[str, tuple[str, ...]] = field(default_factory=dict)


class TeamRegistry:
    def __init__(self, competition: str, teams: dict[str, Team]):
        self.competition = competition
        self.teams = teams
        self._index: dict[tuple[str, str], str] = {}
        for team in teams.values():
            if not TEAM_ID_RE.match(team.id):
                raise ConfigError(f"invalid team id {team.id!r} (use lowercase-kebab-case)")
            for provider, values in team.providers.items():
                for value in values:
                    key = (provider, str(value))
                    other = self._index.get(key)
                    if other and other != team.id:
                        raise ConfigError(
                            f"{provider} alias {value!r} maps to both {other!r} and {team.id!r}"
                        )
                    self._index[key] = team.id

    @classmethod
    def load(cls, competition: str, config_dir: Path | None = None) -> TeamRegistry:
        path = (config_dir or CONFIG_DIR) / "teams" / f"{competition}.toml"
        try:
            raw = tomllib.loads(path.read_text())
        except FileNotFoundError as e:
            raise ConfigError(f"no team registry for {competition}: {path}") from e
        teams: dict[str, Team] = {}
        for tid, body in raw.get("teams", {}).items():
            providers = {
                p: tuple(str(x) for x in (v if isinstance(v, list) else [v]))
                for p, v in body.get("providers", {}).items()
            }
            teams[tid] = Team(id=tid, name=body["name"], providers=providers)
        return cls(competition, teams)

    def resolve(self, provider: str, value: str | int) -> str:
        """Return the canonical team id for a provider's name/id, or raise."""
        tid = self._index.get((provider, str(value)))
        if tid is None:
            raise UnknownTeamError(provider, self.competition, str(value))
        return tid

    def name(self, team_id: str) -> str:
        return self.teams[team_id].name

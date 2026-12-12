"""Structured error types. Failures are explicit and typed; nothing is silently guessed."""

from __future__ import annotations


class SorenError(Exception):
    """Base class for all Soren errors."""


class ConfigError(SorenError):
    """Configuration is missing or invalid."""


class UnknownTeamError(SorenError):
    """A provider used a team name/id that has no explicit mapping."""

    def __init__(self, provider: str, competition: str, value: str):
        self.provider, self.competition, self.value = provider, competition, value
        super().__init__(
            f"No mapping for {provider} team {value!r} in {competition}. "
            f"Add it as an alias in config/teams/{competition}.toml after verifying it."
        )


class ProviderError(SorenError):
    """A data provider call failed. `kind` is machine-readable for run logs."""

    KINDS = ("timeout", "network", "http", "rate_limited", "budget_exhausted", "auth", "parse")

    def __init__(self, provider: str, kind: str, message: str, status: int | None = None):
        if kind not in self.KINDS:
            raise ValueError(f"unknown ProviderError kind {kind!r}")
        self.provider, self.kind, self.status = provider, kind, status
        super().__init__(f"[{provider}:{kind}] {message}")


class DataValidationError(SorenError):
    """An external payload failed validation and was rejected."""


class JobAlreadyRunningError(SorenError):
    """Another run of the same job holds the lock."""

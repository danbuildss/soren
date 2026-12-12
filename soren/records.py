"""Validated records produced by provider adapters (before they touch the database)."""

from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FixtureStatus(StrEnum):
    SCHEDULED = "scheduled"
    FINISHED = "finished"
    POSTPONED = "postponed"
    ABANDONED = "abandoned"
    CANCELLED = "cancelled"
    # Kickoff has passed but the source has no result. Never treated as a result.
    RESULT_UNAVAILABLE = "result_unavailable"


class MatchRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    competition: str
    season: str = Field(pattern=r"^\d{4}-\d{2}$")
    provider: str
    provider_key: str
    home_team_id: str
    away_team_id: str
    round: str | None = None
    kickoff_date: date  # local date as published by the source
    kickoff_local_time: time | None = None
    kickoff_utc: datetime | None = None  # None when the source gives no time
    status: FixtureStatus
    home_goals: int | None = Field(default=None, ge=0, le=30)
    away_goals: int | None = Field(default=None, ge=0, le=30)
    home_goals_ht: int | None = Field(default=None, ge=0, le=30)
    away_goals_ht: int | None = Field(default=None, ge=0, le=30)

    @model_validator(mode="after")
    def _consistent(self) -> MatchRecord:
        if self.home_team_id == self.away_team_id:
            raise ValueError("a team cannot play itself")
        has_ft = self.home_goals is not None and self.away_goals is not None
        if (self.home_goals is None) != (self.away_goals is None):
            raise ValueError("full-time score must have both sides or neither")
        if (self.home_goals_ht is None) != (self.away_goals_ht is None):
            raise ValueError("half-time score must have both sides or neither")
        if self.status is FixtureStatus.FINISHED and not has_ft:
            raise ValueError("finished match requires a full-time score")
        if self.status is not FixtureStatus.FINISHED and has_ft:
            raise ValueError(f"{self.status} match must not carry a score")
        if self.home_goals_ht is not None and has_ft:
            if self.home_goals_ht > self.home_goals or self.away_goals_ht > self.away_goals:
                raise ValueError("half-time score exceeds full-time score")
        if self.kickoff_utc is not None and self.kickoff_utc.tzinfo is None:
            raise ValueError("kickoff_utc must be timezone-aware")
        return self


class IssueAction(StrEnum):
    REPAIRED = "repaired"  # value corrected by a documented deterministic rule
    DROPPED_FIELD = "dropped_field"  # an invalid field was removed, record kept
    REJECTED = "rejected"  # record excluded
    FLAGGED = "flagged"  # kept unchanged, needs attention


class DataQualityIssue(BaseModel):
    model_config = ConfigDict(frozen=True)

    provider: str
    competition: str
    season: str
    provider_key: str | None
    code: str
    action: IssueAction
    detail: str
    original: dict | None = None
    corrected: dict | None = None


class ParsedSeason(BaseModel):
    competition: str
    season: str
    provider: str
    source_name: str | None
    matches: list[MatchRecord]
    issues: list[DataQualityIssue]

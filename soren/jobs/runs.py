"""Job run bookkeeping with duplicate-execution protection.

A job can only have one ``running`` row at a time (partial unique index in 0001).
A second concurrent start records a ``skipped`` run and raises JobAlreadyRunningError.
Runs left ``running`` past ``stale_after`` (e.g. the runner was killed) are marked failed.
The default (25 min) must stay longer than the longest workflow timeout (20 min).
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta

import psycopg
from psycopg.types.json import Jsonb

from soren.errors import JobAlreadyRunningError, ProviderError, SorenError


@dataclass
class Run:
    id: int
    job: str
    summary: dict = field(default_factory=dict)


def _git_sha() -> str | None:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=5, check=True).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


@contextmanager
def job_run(conn: psycopg.Connection, job: str, *, trigger: str = "cli",
            params: dict | None = None,
            stale_after: timedelta = timedelta(minutes=25)) -> Iterator[Run]:
    """`conn` must be in autocommit mode so run rows are visible immediately."""
    params = params or {}
    conn.execute(
        """update soren.agent_runs set status='failed', finished_at=now(), error_kind='stale',
             error_message='run exceeded stale_after without finishing (runner likely killed)'
           where job=%s and status='running' and started_at < now() - %s""",
        (job, stale_after),
    )
    try:
        row = conn.execute(
            """insert into soren.agent_runs (job, trigger, status, params, git_sha)
               values (%s, %s, 'running', %s, %s) returning id""",
            (job, trigger, Jsonb(params), _git_sha()),
        ).fetchone()
    except psycopg.errors.UniqueViolation:
        conn.execute(
            """insert into soren.agent_runs
                 (job, trigger, status, params, error_kind, error_message, finished_at, git_sha)
               values (%s, %s, 'skipped', %s, 'already_running',
                       'another run of this job is in progress', now(), %s)""",
            (job, trigger, Jsonb(params), _git_sha()),
        )
        raise JobAlreadyRunningError(f"job {job!r} is already running") from None

    run = Run(id=row["id"], job=job)
    try:
        yield run
    except BaseException as e:
        kind = e.kind if isinstance(e, ProviderError) else type(e).__name__
        conn.execute(
            """update soren.agent_runs set status='failed', finished_at=now(), summary=%s,
                 error_kind=%s, error_message=%s where id=%s""",
            (Jsonb(run.summary), kind, str(e)[:2000], run.id),
        )
        raise
    else:
        failed = run.summary.get("failed")
        conn.execute(
            """update soren.agent_runs set status=%s, finished_at=now(), summary=%s,
                 error_kind=%s, error_message=%s where id=%s""",
            ("failed" if failed else "succeeded", Jsonb(run.summary),
             "partial_failure" if failed else None,
             f"failed parts: {failed}" if failed else None, run.id),
        )
        if failed:
            raise SorenError(f"job {job} finished with failures: {failed}")

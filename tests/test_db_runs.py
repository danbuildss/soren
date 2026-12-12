import threading

import pytest

from soren.errors import JobAlreadyRunningError, ProviderError, SorenError
from soren.jobs.runs import job_run

pytestmark = pytest.mark.db


def runs(c):
    return c.execute("select job, status, error_kind from soren.agent_runs order by id").fetchall()


def test_success_and_failure_are_recorded(aconn):
    with job_run(aconn, "j", trigger="test") as r:
        r.summary["n"] = 1
    with pytest.raises(ProviderError):
        with job_run(aconn, "j", trigger="test"):
            raise ProviderError("p", "timeout", "slow")
    assert [(x["status"], x["error_kind"]) for x in runs(aconn)] == [
        ("succeeded", None), ("failed", "timeout")]


def test_partial_failure_marks_run_failed(aconn):
    with pytest.raises(SorenError, match="failures"):
        with job_run(aconn, "j", trigger="test") as r:
            r.summary["failed"] = ["2026-27"]
    assert runs(aconn)[-1]["error_kind"] == "partial_failure"


def test_duplicate_concurrent_run_is_skipped(aconn, db_url):
    from soren.db.connection import connect

    with job_run(aconn, "ingest", trigger="test"):
        with connect(db_url, autocommit=True) as other:
            with pytest.raises(JobAlreadyRunningError):
                with job_run(other, "ingest", trigger="test"):
                    pytest.fail("second run must not start")
        # a different job is not blocked
        with connect(db_url, autocommit=True) as other:
            with job_run(other, "other-job", trigger="test"):
                pass
    statuses = [(x["job"], x["status"]) for x in runs(aconn)]
    assert sorted(statuses) == [("ingest", "skipped"), ("ingest", "succeeded"),
                                ("other-job", "succeeded")]


def test_truly_parallel_starts_only_one_wins(db_url):
    from soren.db.connection import connect

    barrier, release = threading.Barrier(5), threading.Event()
    outcomes = []

    def worker():
        with connect(db_url, autocommit=True) as c:
            barrier.wait()
            try:
                with job_run(c, "race", trigger="test"):
                    outcomes.append("ran")
                    release.wait(5)
            except JobAlreadyRunningError:
                outcomes.append("skipped")
                if outcomes.count("skipped") == 4:
                    release.set()

    ts = [threading.Thread(target=worker) for _ in range(5)]
    [t.start() for t in ts]
    [t.join(10) for t in ts]
    assert sorted(outcomes) == ["ran"] + ["skipped"] * 4


def test_stale_running_row_is_reaped(aconn):
    aconn.execute("insert into soren.agent_runs (job, trigger, status, started_at) "
                  "values ('j', 'test', 'running', now() - interval '45 minutes')")
    with job_run(aconn, "j", trigger="test"):
        pass
    assert [(x["status"], x["error_kind"]) for x in runs(aconn)] == [
        ("failed", "stale"), ("succeeded", None)]

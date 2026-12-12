from __future__ import annotations

import json
import os
from datetime import UTC, datetime

import httpx
import pytest

from soren.config import get_competition
from soren.http import Budget, ProviderClient
from soren.identity import TeamRegistry


@pytest.fixture(scope="session")
def registry() -> TeamRegistry:
    return TeamRegistry.load("en.1")


@pytest.fixture(scope="session")
def comp():
    return get_competition("en.1")


AS_OF = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


def m(team1, team2, date, score=..., time="15:00", rnd="Matchday 2"):
    d = {"round": rnd, "date": date, "time": time, "team1": team1, "team2": team2}
    if score is not ...:
        d["score"] = score
    return d


def mock_client(routes: dict[str, object], provider="openfootball", budget=100, **kw):
    """routes: url-suffix -> payload (dict -> 200 JSON) | int status | callable(request)."""
    calls = []

    def handler(request: httpx.Request):
        calls.append(str(request.url))
        for suffix, val in routes.items():
            if str(request.url).endswith(suffix):
                if callable(val):
                    return val(request)
                if isinstance(val, int):
                    return httpx.Response(val)
                return httpx.Response(200, content=json.dumps(val).encode())
        return httpx.Response(404)

    client = ProviderClient(provider, Budget(provider, budget),
                            transport=httpx.MockTransport(handler), sleep=lambda s: None, **kw)
    client.calls = calls
    return client


# ---------------------------------------------------------------- database
DB_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture
def db_url():
    if not DB_URL:
        pytest.skip("TEST_DATABASE_URL not set")
    from soren.db.connection import connect
    from soren.db.migrate import migrate

    with connect(DB_URL, autocommit=True) as conn:
        conn.execute("drop schema if exists soren cascade")
        migrate(conn)
    return DB_URL


@pytest.fixture
def conn(db_url):
    from soren.db.connection import connect

    with connect(db_url) as c:
        yield c


@pytest.fixture
def aconn(db_url):
    from soren.db.connection import connect

    with connect(db_url, autocommit=True) as c:
        yield c

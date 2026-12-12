"""API-Football (API-Sports v3) adapter — Phase 1b: access verification only.

Docs: https://www.api-football.com/documentation-v3
Auth: header ``x-apisports-key``. Note: the API reports many errors with HTTP 200 and a
non-empty ``errors`` field, so every response body is checked.
Fixture/injury/lineup endpoints are added in Phase 2 once live payloads are verified.
"""

from __future__ import annotations

from soren.errors import ProviderError
from soren.http import Budget, ProviderClient

PROVIDER = "api_football"
BASE_URL = "https://v3.football.api-sports.io"


def make_client(key: str, budget: Budget, **kw) -> ProviderClient:
    return ProviderClient(PROVIDER, budget, base_url=BASE_URL,
                          headers={"x-apisports-key": key}, **kw)


def checked_json(client: ProviderClient, path: str, params: dict | None = None) -> dict:
    data = client.get(path, params).json()
    if not isinstance(data, dict):
        raise ProviderError(PROVIDER, "parse", f"{path}: expected an object")
    errors = data.get("errors")
    if errors:  # list or dict, non-empty means failure
        text = str(errors)
        kind = "auth" if any(w in text.lower() for w in ("key", "token", "subscription")) else (
            "rate_limited" if "limit" in text.lower() else "http")
        raise ProviderError(PROVIDER, kind, f"{path}: {text[:300]}")
    return data


def check_status(client: ProviderClient) -> dict:
    """Return plan and quota. Personal account fields are deliberately not returned."""
    resp = checked_json(client, "/status").get("response") or {}
    sub = resp.get("subscription") or {}
    req = resp.get("requests") or {}
    return {
        "plan": sub.get("plan"),
        "active": sub.get("active"),
        "subscription_end": sub.get("end"),
        "requests_today": req.get("current"),
        "daily_limit": req.get("limit_day"),
    }

"""Provider HTTP client: retries with backoff, daily request budgets, optional disk cache,
and a structured record of every request attempt (for the `api_requests` table).

Every failure surfaces as a :class:`ProviderError` with a machine-readable ``kind``.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx

from soren.errors import ProviderError

USER_AGENT = "soren-research/0.1 (+private research system)"
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


@dataclass
class RequestRecord:
    provider: str
    method: str
    url: str
    status: int | None
    duration_ms: int
    attempt: int
    from_cache: bool
    error_kind: str | None
    requested_at: datetime


@dataclass
class Budget:
    """Hard per-provider request budget. `used` is seeded from today's persisted count."""

    provider: str
    limit: int
    used: int = 0

    def consume(self) -> None:
        if self.used >= self.limit:
            raise ProviderError(
                self.provider,
                "budget_exhausted",
                f"daily request budget of {self.limit} reached; refusing further calls",
            )
        self.used += 1

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used)


@dataclass
class Response:
    status: int
    body: bytes
    headers: dict[str, str]
    url: str
    retrieved_at: datetime
    from_cache: bool = False

    def json(self):
        try:
            return json.loads(self.body)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise ProviderError("unknown", "parse", f"response from {self.url} is not JSON") from e

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()


@dataclass
class ProviderClient:
    provider: str
    budget: Budget
    base_url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    timeout: float = 20.0
    max_attempts: int = 4
    backoff_base: float = 1.0
    cache_dir: Path | None = None
    cache_ttl_seconds: int = 0
    transport: httpx.BaseTransport | None = None
    on_request: Callable[[RequestRecord], None] | None = None
    sleep: Callable[[float], None] = time.sleep
    records: list[RequestRecord] = field(default_factory=list)

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            headers={"User-Agent": USER_AGENT, **self.headers},
            timeout=self.timeout,
            transport=self.transport,
            follow_redirects=True,
        )

    def _record(self, rec: RequestRecord) -> None:
        self.records.append(rec)
        if self.on_request:
            self.on_request(rec)

    def _cache_path(self, url: str, params: dict | None) -> Path | None:
        if not self.cache_dir or self.cache_ttl_seconds <= 0:
            return None
        key = hashlib.sha256(json.dumps([url, params or {}], sort_keys=True).encode()).hexdigest()
        return self.cache_dir / self.provider / f"{key}.json"

    def get(self, url: str, params: dict | None = None) -> Response:
        cache_path = self._cache_path(url, params)
        if cache_path and cache_path.exists():
            age = time.time() - cache_path.stat().st_mtime
            if age < self.cache_ttl_seconds:
                meta = json.loads(cache_path.read_text())
                self._record(
                    RequestRecord(self.provider, "GET", meta["url"], meta["status"], 0, 0, True,
                                  None, datetime.now(UTC))
                )
                return Response(
                    status=meta["status"],
                    body=bytes.fromhex(meta["body_hex"]),
                    headers=meta["headers"],
                    url=meta["url"],
                    retrieved_at=datetime.fromisoformat(meta["retrieved_at"]),
                    from_cache=True,
                )

        last_error: ProviderError | None = None
        with self._client() as client:
            for attempt in range(1, self.max_attempts + 1):
                self.budget.consume()  # every real attempt counts against the budget
                started = time.monotonic()
                requested_at = datetime.now(UTC)
                try:
                    r = client.get(url, params=params)
                except httpx.TimeoutException as e:
                    last_error = ProviderError(self.provider, "timeout", f"GET {url} timed out")
                    last_error.__cause__ = e
                    self._record(RequestRecord(self.provider, "GET", url, None,
                                               _ms(started), attempt, False, "timeout",
                                               requested_at))
                except httpx.TransportError as e:
                    last_error = ProviderError(self.provider, "network", f"GET {url}: {e}")
                    self._record(RequestRecord(self.provider, "GET", url, None,
                                               _ms(started), attempt, False, "network",
                                               requested_at))
                else:
                    kind = _classify(r.status_code)
                    self._record(RequestRecord(self.provider, "GET", str(r.url), r.status_code,
                                               _ms(started), attempt, False, kind, requested_at))
                    if kind is None:
                        resp = Response(r.status_code, r.content, dict(r.headers), str(r.url),
                                        datetime.now(UTC))
                        if cache_path:
                            _write_cache(cache_path, resp)
                        return resp
                    last_error = ProviderError(
                        self.provider, kind, f"GET {url} -> HTTP {r.status_code}", r.status_code
                    )
                    if r.status_code not in RETRYABLE_STATUS:
                        raise last_error
                    retry_after = _retry_after(r.headers.get("Retry-After"))
                    if attempt < self.max_attempts:
                        self.sleep(retry_after or self.backoff_base * 2 ** (attempt - 1))
                        continue
                    break
                if attempt < self.max_attempts:
                    self.sleep(self.backoff_base * 2 ** (attempt - 1))
        assert last_error is not None
        raise last_error


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _classify(status: int) -> str | None:
    if 200 <= status < 300:
        return None
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "rate_limited"
    return "http"


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return min(float(value), 120.0)
    except ValueError:
        return None


def _write_cache(path: Path, resp: Response) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "status": resp.status, "url": resp.url, "headers": resp.headers,
        "retrieved_at": resp.retrieved_at.isoformat(), "body_hex": resp.body.hex(),
    }))

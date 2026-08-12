"""Disposable fault state for safe local recovery exercises."""

from __future__ import annotations

from typing import Protocol
from uuid import uuid4

from redis import Redis
from redis.exceptions import RedisError


class FailureRegistry(Protocol):
    def arm(self, *, run_id: str, failure: str) -> None: ...

    def consume(self, *, run_id: str) -> str | None: ...

    def acquire(self, *, run_id: str) -> str | None: ...

    def release(self, *, run_id: str, token: str) -> None: ...


class InMemoryFailureRegistry:
    def __init__(self) -> None:
        self._failures: dict[str, str] = {}
        self._locks: dict[str, str] = {}

    def arm(self, *, run_id: str, failure: str) -> None:
        self._failures[run_id] = failure

    def consume(self, *, run_id: str) -> str | None:
        return self._failures.pop(run_id, None)

    def acquire(self, *, run_id: str) -> str | None:
        if run_id in self._locks:
            return None
        token = uuid4().hex
        self._locks[run_id] = token
        return token

    def release(self, *, run_id: str, token: str) -> None:
        if self._locks.get(run_id) == token:
            del self._locks[run_id]


class RedisFailureRegistry:
    """Redis-backed fault flags; business truth never depends on this store."""

    def __init__(self, client: Redis) -> None:
        self._client = client

    @classmethod
    def from_url(cls, url: str) -> RedisFailureRegistry:
        client = Redis.from_url(url, decode_responses=True, health_check_interval=2)
        client.ping()
        return cls(client)

    @staticmethod
    def _key(run_id: str) -> str:
        return f"shoppilot:fault:{run_id}"

    @staticmethod
    def _lock_key(run_id: str) -> str:
        return f"shoppilot:lock:{run_id}"

    def arm(self, *, run_id: str, failure: str) -> None:
        self._client.set(self._key(run_id), failure, ex=900)

    def consume(self, *, run_id: str) -> str | None:
        return self._client.getdel(self._key(run_id))

    def acquire(self, *, run_id: str) -> str | None:
        token = uuid4().hex
        acquired = self._client.set(self._lock_key(run_id), token, nx=True, ex=60)
        return token if acquired else None

    def release(self, *, run_id: str, token: str) -> None:
        key = self._lock_key(run_id)
        if self._client.get(key) == token:
            self._client.delete(key)


def create_failure_registry(*, redis_enabled: bool, redis_url: str) -> FailureRegistry:
    """Use Redis when reachable; local safety still works without the cache."""
    if not redis_enabled:
        return InMemoryFailureRegistry()
    try:
        return RedisFailureRegistry.from_url(redis_url)
    except RedisError:
        return InMemoryFailureRegistry()

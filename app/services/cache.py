"""Thread-safe TTL cache with remaining-TTL lookup, stale fallback, and hit-rate metrics."""

from __future__ import annotations

import threading
import time
from typing import Any, Generic, TypeVar

T = TypeVar("T")


class TTLCache(Generic[T]):
    def __init__(self, ttl_seconds: int = 3600, stale_ttl_seconds: int = 600, max_size: int = 512) -> None:
        self.ttl_seconds = max(1, ttl_seconds)
        self.stale_ttl_seconds = max(0, stale_ttl_seconds)
        self.max_size = max(16, max_size)
        # key -> (inserted_at, expires_at, stale_until, value)
        self._store: dict[str, tuple[float, float, float, T]] = {}
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.stale_hits = 0

    def get(self, key: str) -> T | None:
        value, _ = self.get_with_meta(key)
        return value

    def get_with_meta(self, key: str) -> tuple[T | None, int]:
        """Return (value, remaining_ttl_seconds) if fresh; otherwise (None, 0)."""
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                self.misses += 1
                return None, 0
            _, expires_at, stale_until, value = entry
            if now < expires_at:
                self.hits += 1
                return value, max(1, int(expires_at - now))
            if now >= stale_until:
                self._store.pop(key, None)
            self.misses += 1
            return None, 0

    def get_age_seconds(self, key: str) -> float | None:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            inserted_at, _, stale_until, _ = entry
            if now >= stale_until:
                self._store.pop(key, None)
                return None
            return max(0.0, now - inserted_at)

    def get_stale(self, key: str) -> T | None:
        """Return the last cached value even if expired, as long as it's within stale_ttl_seconds."""
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            _, _, stale_until, value = entry
            if now < stale_until:
                self.stale_hits += 1
                return value
            self._store.pop(key, None)
            return None

    def set(self, key: str, value: T, ttl_seconds: int | None = None) -> int:
        ttl = self.ttl_seconds if ttl_seconds is None else max(1, ttl_seconds)
        now = time.monotonic()
        expires_at = now + ttl
        stale_until = expires_at + self.stale_ttl_seconds
        with self._lock:
            if len(self._store) >= self.max_size and key not in self._store:
                self._evict_expired_or_oldest(now)
            self._store[key] = (now, expires_at, stale_until, value)
        return ttl

    def _evict_expired_or_oldest(self, now: float) -> None:
        expired = [k for k, (_, _, stale_until, _) in self._store.items() if now >= stale_until]
        for k in expired:
            self._store.pop(k, None)
        if len(self._store) >= self.max_size and self._store:
            oldest_key = min(self._store, key=lambda k: self._store[k][1])
            self._store.pop(oldest_key, None)

    def size(self) -> int:
        now = time.monotonic()
        with self._lock:
            expired = [k for k, (_, _, stale_until, _) in self._store.items() if now >= stale_until]
            for k in expired:
                self._store.pop(k, None)
            return sum(1 for _, exp, _, _ in self._store.values() if now < exp)

    def stats(self) -> dict[str, Any]:
        with self._lock:
            total = self.hits + self.misses
            hit_rate = round((self.hits / total) * 100.0, 1) if total > 0 else 0.0
            return {
                "hits": self.hits,
                "misses": self.misses,
                "stale_hits": self.stale_hits,
                "hit_rate_pct": hit_rate,
            }

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self.hits = 0
            self.misses = 0
            self.stale_hits = 0

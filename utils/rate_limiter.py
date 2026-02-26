"""Simple rate limiter for API calls and scraping."""

import time
from collections import defaultdict
from threading import Lock


class RateLimiter:
    """Per-domain rate limiter with configurable delay."""

    def __init__(self, default_delay: float = 2.0):
        self._default_delay = default_delay
        self._last_call: dict[str, float] = defaultdict(float)
        self._delays: dict[str, float] = {}
        self._lock = Lock()

    def set_delay(self, domain: str, delay: float):
        self._delays[domain] = delay

    def wait(self, domain: str = "default"):
        with self._lock:
            delay = self._delays.get(domain, self._default_delay)
            elapsed = time.monotonic() - self._last_call[domain]
            if elapsed < delay:
                time.sleep(delay - elapsed)
            self._last_call[domain] = time.monotonic()


# Global instance
rate_limiter = RateLimiter()

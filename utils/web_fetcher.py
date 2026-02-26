"""HTTP fetching with retries, rate limiting, and caching."""

import hashlib
import json
import time
from pathlib import Path

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

import config
from utils.rate_limiter import rate_limiter


class WebFetcher:
    """Fetch web pages and API responses with built-in resilience."""

    def __init__(self, cache_dir: Path | None = None):
        self._cache_dir = cache_dir or config.CACHE_DIR
        self._client = httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            headers={"User-Agent": "OpportunityEngine/1.0 (research bot)"},
        )

    def _cache_key(self, url: str, params: dict | None = None) -> Path:
        raw = url + json.dumps(params or {}, sort_keys=True)
        h = hashlib.sha256(raw.encode()).hexdigest()[:16]
        return self._cache_dir / f"{h}.json"

    def get_cached(self, url: str, params: dict | None = None, max_age: int = 3600) -> dict | None:
        cache_file = self._cache_key(url, params)
        if cache_file.exists():
            data = json.loads(cache_file.read_text())
            if time.time() - data.get("_cached_at", 0) < max_age:
                return data.get("_payload")
        return None

    def _save_cache(self, url: str, params: dict | None, payload):
        cache_file = self._cache_key(url, params)
        cache_file.write_text(json.dumps({
            "_cached_at": time.time(),
            "_url": url,
            "_payload": payload,
        }))

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def get(self, url: str, params: dict | None = None, domain: str = "default",
            use_cache: bool = True, cache_max_age: int = 3600) -> httpx.Response:
        if use_cache:
            cached = self.get_cached(url, params, cache_max_age)
            if cached is not None:
                # Return a mock-like response with cached data
                resp = httpx.Response(200, json=cached)
                return resp

        rate_limiter.wait(domain)
        resp = self._client.get(url, params=params)
        resp.raise_for_status()

        if use_cache:
            try:
                self._save_cache(url, params, resp.json())
            except (json.JSONDecodeError, ValueError):
                pass

        return resp

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def get_html(self, url: str, domain: str = "default") -> str:
        rate_limiter.wait(domain)
        resp = self._client.get(url)
        resp.raise_for_status()
        return resp.text

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


# Global instance
fetcher = WebFetcher()

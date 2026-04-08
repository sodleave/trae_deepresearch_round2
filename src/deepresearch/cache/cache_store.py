from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any


class CacheStore:
    def __init__(self, cache_dir: str, query_ttl_s: int, url_ttl_s: int) -> None:
        self.cache_dir = cache_dir
        self.query_ttl_s = query_ttl_s
        self.url_ttl_s = url_ttl_s
        os.makedirs(cache_dir, exist_ok=True)
        self.query_path = os.path.join(cache_dir, "query_cache.json")
        self.url_path = os.path.join(cache_dir, "url_cache.json")
        self._query_cache = self._load(self.query_path)
        self._url_cache = self._load(self.url_path)

    def _load(self, path: str) -> dict[str, Any]:
        if not os.path.exists(path):
            return {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def _save(self, path: str, data: dict[str, Any]) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    @staticmethod
    def _hash_key(raw: str) -> str:
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get_query(self, query: str) -> Any | None:
        key = self._hash_key(query.strip().lower())
        row = self._query_cache.get(key)
        if not row:
            return None
        if time.time() - row["ts"] > self.query_ttl_s:
            return None
        return row["value"]

    def set_query(self, query: str, value: Any) -> None:
        key = self._hash_key(query.strip().lower())
        self._query_cache[key] = {"ts": time.time(), "value": value}
        self._save(self.query_path, self._query_cache)

    def get_url(self, url: str) -> str | None:
        key = self._hash_key(url.strip())
        row = self._url_cache.get(key)
        if not row:
            return None
        if time.time() - row["ts"] > self.url_ttl_s:
            return None
        return row["value"]

    def set_url(self, url: str, value: str) -> None:
        key = self._hash_key(url.strip())
        self._url_cache[key] = {"ts": time.time(), "value": value}
        self._save(self.url_path, self._url_cache)

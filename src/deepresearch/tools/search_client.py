from __future__ import annotations

import asyncio
from typing import Any

import requests

from ..cache.cache_store import CacheStore


class SearchClient:
    def __init__(self, tavily_api_key: str, serper_api_key: str, cache: CacheStore, timeout_s: int = 30) -> None:
        self.tavily_api_key = tavily_api_key
        self.serper_api_key = serper_api_key
        self.cache = cache
        self.timeout_s = timeout_s

    async def search(self, query: str, top_k: int = 8) -> list[dict[str, Any]]:
        cached = self.cache.get_query(query)
        if cached is not None:
            return cached

        results = await asyncio.to_thread(self._search_tavily, query, top_k)
        if not results:
            results = await asyncio.to_thread(self._search_serper, query, top_k)

        self.cache.set_query(query, results)
        return results

    def _search_tavily(self, query: str, top_k: int) -> list[dict[str, Any]]:
        if not self.tavily_api_key:
            return []
        url = "https://api.tavily.com/search"
        payload = {
            "api_key": self.tavily_api_key,
            "query": query,
            "max_results": top_k,
            "search_depth": "advanced",
        }
        try:
            r = requests.post(url, json=payload, timeout=self.timeout_s)
            r.raise_for_status()
            data = r.json()
            items = []
            for it in data.get("results", []):
                items.append(
                    {
                        "url": it.get("url", ""),
                        "title": it.get("title", ""),
                        "snippet": it.get("content", ""),
                    }
                )
            return items
        except Exception:
            return []

    def _search_serper(self, query: str, top_k: int) -> list[dict[str, Any]]:
        if not self.serper_api_key:
            return []
        url = "https://google.serper.dev/search"
        headers = {"X-API-KEY": self.serper_api_key, "Content-Type": "application/json"}
        payload = {"q": query, "num": top_k}
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=self.timeout_s)
            r.raise_for_status()
            data = r.json()
            items = []
            for it in data.get("organic", []):
                items.append(
                    {
                        "url": it.get("link", ""),
                        "title": it.get("title", ""),
                        "snippet": it.get("snippet", ""),
                    }
                )
            return items
        except Exception:
            return []

from __future__ import annotations

import asyncio
import re

import requests

from ..cache.cache_store import CacheStore


class ReaderClient:
    def __init__(self, jina_api_key: str, cache: CacheStore, timeout_s: int = 30) -> None:
        self.jina_api_key = jina_api_key
        self.cache = cache
        self.timeout_s = timeout_s

    async def read(self, url: str) -> str:
        cached = self.cache.get_url(url)
        if cached is not None:
            return cached

        content = await asyncio.to_thread(self._read_by_jina, url)
        if not content:
            content = await asyncio.to_thread(self._read_fallback, url)
        self.cache.set_url(url, content)
        return content

    def _read_by_jina(self, url: str) -> str:
        endpoint = f"https://r.jina.ai/http://{url.replace('https://', '').replace('http://', '')}"
        headers = {}
        if self.jina_api_key:
            headers["Authorization"] = f"Bearer {self.jina_api_key}"
        try:
            r = requests.get(endpoint, headers=headers, timeout=self.timeout_s)
            r.raise_for_status()
            return r.text
        except Exception:
            return ""

    def _read_fallback(self, url: str) -> str:
        try:
            r = requests.get(url, timeout=self.timeout_s)
            r.raise_for_status()
            html = r.text
            text = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
            text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text).strip()
            return text[:20000]
        except Exception:
            return ""

from __future__ import annotations

import asyncio
import json
from typing import Any

import requests


class LlmClient:
    def __init__(self, api_base: str, api_key: str, model: str, timeout_s: int = 60) -> None:
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_s = timeout_s

    async def chat_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        raw = await asyncio.to_thread(self._chat, system_prompt, user_prompt)
        try:
            return json.loads(raw)
        except Exception:
            start = raw.find("{")
            end = raw.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    return json.loads(raw[start : end + 1])
                except Exception:
                    pass
        raise ValueError("LLM_JSON_PARSE_ERROR")

    async def chat_text(self, system_prompt: str, user_prompt: str) -> str:
        return await asyncio.to_thread(self._chat, system_prompt, user_prompt)

    def _chat(self, system_prompt: str, user_prompt: str) -> str:
        url = f"{self.api_base}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        r = requests.post(url, headers=headers, json=payload, timeout=self.timeout_s)
        r.raise_for_status()
        data = r.json()
        return data["choices"][0]["message"]["content"]

from __future__ import annotations

import json
from typing import Any

from ..tools.llm_client import LlmClient


class WebSummarizerAgent:
    def __init__(self, llm: LlmClient, prompt_text: str) -> None:
        self.llm = llm
        self.prompt_text = prompt_text

    async def summarize(self, question: str, target: str, pages: list[dict[str, str]]) -> list[dict[str, Any]]:
        payload = {"question": question, "search_target": target, "pages": pages}
        data = await self.llm.chat_json(self.prompt_text, json.dumps(payload, ensure_ascii=False))
        facts = data.get("facts", [])
        if not isinstance(facts, list):
            return []
        clean = []
        for f in facts:
            if not isinstance(f, dict):
                continue
            clean.append(
                {
                    "fact_text": str(f.get("fact_text", "")).strip(),
                    "evidence_urls": list(f.get("evidence_urls", [])),
                    "confidence": float(f.get("confidence", 0.5)),
                    "supports_question_part": str(f.get("supports_question_part", "")).strip(),
                }
            )
        return [x for x in clean if x["fact_text"]]

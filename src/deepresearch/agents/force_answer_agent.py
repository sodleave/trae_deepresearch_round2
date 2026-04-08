from __future__ import annotations

import json
from typing import Any

from ..tools.llm_client import LlmClient


class ForceAnswerAgent:
    def __init__(self, llm: LlmClient, prompt_text: str) -> None:
        self.llm = llm
        self.prompt_text = prompt_text

    async def answer(self, payload: dict[str, Any]) -> dict[str, Any]:
        data = await self.llm.chat_json(self.prompt_text, json.dumps(payload, ensure_ascii=False))
        return {
            "final_answer": str(data.get("final_answer", "")).strip(),
            "supporting_facts": list(data.get("supporting_facts", [])),
            "risk_flag": str(data.get("risk_flag", "high")),
        }

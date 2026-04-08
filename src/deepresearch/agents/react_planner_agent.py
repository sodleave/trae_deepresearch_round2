from __future__ import annotations

import json
from typing import Any

from ..tools.llm_client import LlmClient


class ReactPlannerAgent:
    def __init__(self, llm: LlmClient, prompt_text: str) -> None:
        self.llm = llm
        self.prompt_text = prompt_text

    async def plan(self, llm_context: dict[str, Any]) -> dict[str, Any]:
        user_prompt = json.dumps(llm_context, ensure_ascii=False)
        data = await self.llm.chat_json(self.prompt_text, user_prompt)
        self._validate(data)
        return data

    def _validate(self, data: dict[str, Any]) -> None:
        action = data.get("action")
        if action not in {"answer", "search", "read"}:
            raise ValueError("PLAN_PARSE_ERROR")
        if "think" not in data or not isinstance(data["think"], dict):
            raise ValueError("PLAN_PARSE_ERROR")
        think = data["think"]
        required = {"new_facts", "conflicts_detected", "candidate_answers", "next_gap"}
        if not required.issubset(set(think.keys())):
            raise ValueError("PLAN_PARSE_ERROR")

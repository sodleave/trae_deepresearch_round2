from __future__ import annotations

import re


class AnswerValidator:
    def __init__(self) -> None:
        self.year_re = re.compile(r"^\d{4}$")
        self.num_re = re.compile(r"^\d+(\.\d+)?$")

    def normalize(self, answer: str) -> str:
        text = answer.strip()
        text = re.sub(r"^[\"'“”‘’\s]+|[\"'“”‘’\s]+$", "", text)
        text = re.sub(r"^(答案[:：]\s*)", "", text)
        return text.strip()

    def is_valid(self, answer: str, question: str) -> bool:
        ans = self.normalize(answer)
        if not ans:
            return False
        q = question.lower()
        if "直接回答数字" in question or "只回答数字" in question or "arabic numeral" in q:
            return bool(self.num_re.match(ans))
        if "year" in q or "年份" in question:
            return bool(self.year_re.match(ans) or self.num_re.match(ans))
        if len(ans) > 200:
            return False
        return True

    def repair_once(self, answer: str) -> str:
        text = self.normalize(answer)
        text = text.split("\n")[0].strip()
        if "，" in text and len(text) > 20:
            text = text.split("，")[0]
        return text

from __future__ import annotations

import json
import os
import time
from typing import Any


class JsonLogger:
    def __init__(self, output_dir: str, trace_id: str, question_id: str = "") -> None:
        os.makedirs(output_dir, exist_ok=True)
        self.path = os.path.join(output_dir, f"trace_{trace_id}.jsonl")
        self.trace_id = trace_id
        self.question_id = question_id

    def log(
        self,
        *,
        round_idx: int,
        node: str,
        action: str,
        status: str,
        latency_ms: int = 0,
        error_code: str = "",
        budget_left_s: float = 0.0,
        extra: dict[str, Any] | None = None,
    ) -> None:
        row = {
            "ts": time.time(),
            "trace_id": self.trace_id,
            "question_id": self.question_id,
            "round": round_idx,
            "node": node,
            "action": action,
            "latency_ms": latency_ms,
            "status": status,
            "error_code": error_code,
            "budget_left_s": budget_left_s,
            "extra": extra or {},
        }
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

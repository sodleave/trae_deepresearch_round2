from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any
import time
import uuid


def now_ts() -> float:
    return time.time()


@dataclass
class EvidenceFact:
    fact_text: str
    evidence_urls: list[str] = field(default_factory=list)
    confidence: float = 0.5
    supports_question_part: str = ""
    source_round: int = 0


@dataclass
class AnswerCandidate:
    value: str
    score: float = 0.0
    source_rounds: list[int] = field(default_factory=list)
    evidence_urls: list[str] = field(default_factory=list)


@dataclass
class ConflictRecord:
    left_fact: str
    right_fact: str
    reason: str = ""
    resolved: bool = False


@dataclass
class RoundTrace:
    round_index: int
    think: dict[str, Any]
    act: str
    act_input: Any
    observe: dict[str, Any]
    latency_ms: int
    status: str


@dataclass
class UrlItem:
    url: str
    title: str = ""
    snippet: str = ""
    score: float = 0.0
    source_query: str = ""
    read_done: bool = False


@dataclass
class GlobalState:
    question: str
    start_ts: float
    deadline_ts: float
    round_index: int = 0

    global_facts: list[EvidenceFact] = field(default_factory=list)
    global_candidate_answers: list[AnswerCandidate] = field(default_factory=list)
    global_next_gaps: list[str] = field(default_factory=list)

    url_pool: list[UrlItem] = field(default_factory=list)
    confirmed_facts: list[EvidenceFact] = field(default_factory=list)
    conflicts: list[ConflictRecord] = field(default_factory=list)
    answer_candidates: list[AnswerCandidate] = field(default_factory=list)
    error_observations: list[dict[str, Any]] = field(default_factory=list)
    traces: list[RoundTrace] = field(default_factory=list)

    final_answer: str = ""
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline_ts - now_ts())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

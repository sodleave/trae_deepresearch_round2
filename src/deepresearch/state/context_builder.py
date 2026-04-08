from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .schema import GlobalState


def _trim_text(s: str, max_len: int) -> str:
    if len(s) <= max_len:
        return s
    return s[: max_len - 3] + "..."


def build_llm_context(state: GlobalState, recent_rounds: int = 4) -> dict[str, Any]:
    traces = state.traces[-recent_rounds:]
    old_traces = state.traces[:-recent_rounds] if len(state.traces) > recent_rounds else []

    old_summary = []
    for t in old_traces[-8:]:
        old_summary.append(
            {
                "round": t.round_index,
                "act": t.act,
                "observe": _trim_text(str(t.observe), 180),
            }
        )

    recent = []
    for t in traces:
        recent.append(
            {
                "round": t.round_index,
                "think": t.think,
                "act": t.act,
                "act_input": t.act_input,
                "observe": t.observe,
            }
        )

    facts = [asdict(f) for f in state.global_facts[:40]]
    conflicts = [asdict(c) for c in state.conflicts[:20]]
    candidates = [asdict(c) for c in state.global_candidate_answers[:20]]
    gaps = state.global_next_gaps[:20]

    return {
        "question": state.question,
        "remaining_seconds": state.remaining_seconds(),
        "history_old_summary": old_summary,
        "history_recent_rounds": recent,
        "global_facts": facts,
        "conflicts": conflicts,
        "candidate_answers": candidates,
        "next_gaps": gaps,
        "error_observations": state.error_observations[-10:],
    }

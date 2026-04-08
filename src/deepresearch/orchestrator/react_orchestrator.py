from __future__ import annotations

import asyncio
import json
import time
from dataclasses import asdict
from typing import Any

from ..agents.force_answer_agent import ForceAnswerAgent
from ..agents.react_planner_agent import ReactPlannerAgent
from ..agents.web_summarizer_agent import WebSummarizerAgent
from ..config.settings import Settings
from ..logging.json_logger import JsonLogger
from ..state.context_builder import build_llm_context
from ..state.schema import (
    AnswerCandidate,
    ConflictRecord,
    EvidenceFact,
    GlobalState,
    RoundTrace,
    UrlItem,
    now_ts,
)
from ..tools.reader_client import ReaderClient
from ..tools.search_client import SearchClient
from ..validation.answer_validator import AnswerValidator


class ReactOrchestrator:
    def __init__(
        self,
        settings: Settings,
        planner: ReactPlannerAgent,
        summarizer: WebSummarizerAgent,
        force_agent: ForceAnswerAgent,
        search_client: SearchClient,
        reader_client: ReaderClient,
        validator: AnswerValidator,
        logger: JsonLogger,
    ) -> None:
        self.settings = settings
        self.planner = planner
        self.summarizer = summarizer
        self.force_agent = force_agent
        self.search_client = search_client
        self.reader_client = reader_client
        self.validator = validator
        self.logger = logger

        self.search_sem = asyncio.Semaphore(settings.search_concurrency)
        self.read_sem = asyncio.Semaphore(settings.read_concurrency)

    async def run(self, question: str) -> dict[str, Any]:
        start = now_ts()
        state = GlobalState(question=question, start_ts=start, deadline_ts=start + self.settings.timeout_seconds)

        for ridx in range(1, self.settings.max_rounds + 1):
            state.round_index = ridx
            if state.remaining_seconds() <= self.settings.force_answer_left_seconds:
                break

            t0 = time.time()
            context = build_llm_context(state)
            try:
                plan = await self.planner.plan(context)
                think = plan["think"]
                action = str(plan["action"]).strip().lower()
                action_input = plan["action_input"]
            except Exception as e:
                err = {"error": "PLAN_PARSE_ERROR", "detail": str(e)}
                state.error_observations.append(err)
                self._append_trace(state, ridx, {}, "search", [], err, t0, "error")
                self.logger.log(
                    round_idx=ridx,
                    node="planner",
                    action="search",
                    status="error",
                    error_code="PLAN_PARSE_ERROR",
                    budget_left_s=state.remaining_seconds(),
                )
                continue

            observe: dict[str, Any] = {}
            status = "ok"
            try:
                self._merge_think_to_global(state, think, ridx)
                if action == "search":
                    observe = await self._handle_search(state, action_input)
                elif action == "read":
                    observe = await self._handle_read(state, action_input)
                elif action == "answer":
                    cand = self.validator.repair_once(str(action_input))
                    if self.validator.is_valid(cand, question):
                        state.final_answer = cand
                        observe = {"answered": True}
                        self._append_trace(state, ridx, think, action, action_input, observe, t0, status)
                        self.logger.log(
                            round_idx=ridx,
                            node="orchestrator",
                            action=action,
                            status="ok",
                            latency_ms=int((time.time() - t0) * 1000),
                            budget_left_s=state.remaining_seconds(),
                        )
                        return self._result(state, forced=False)
                    observe = {"error": "INVALID_ANSWER_FORMAT", "raw": str(action_input)}
                    state.error_observations.append(observe)
                    status = "error"
                else:
                    observe = {"error": "UNKNOWN_ACTION", "action": action}
                    state.error_observations.append(observe)
                    status = "error"
            except Exception as e:
                observe = {"error": "ROUND_EXCEPTION", "detail": str(e)}
                state.error_observations.append(observe)
                status = "error"

            self._append_trace(state, ridx, think, action, action_input, observe, t0, status)
            self.logger.log(
                round_idx=ridx,
                node="orchestrator",
                action=action,
                status=status,
                error_code=observe.get("error", ""),
                latency_ms=int((time.time() - t0) * 1000),
                budget_left_s=state.remaining_seconds(),
                extra={"observe": observe},
            )

        forced = await self._force_answer(state)
        return self._result(state, forced=forced)

    def _merge_think_to_global(self, state: GlobalState, think: dict[str, Any], ridx: int) -> None:
        for fact in think.get("new_facts", []):
            text = str(fact).strip()
            if not text:
                continue
            self._upsert_fact(state, EvidenceFact(fact_text=text, confidence=0.4, source_round=ridx))
        for c in think.get("candidate_answers", []):
            val = str(c).strip()
            if not val:
                continue
            self._upsert_candidate(state, val, ridx, add_score=0.2)
        for c in think.get("conflicts_detected", []):
            if isinstance(c, dict):
                left = str(c.get("left", "")).strip()
                right = str(c.get("right", "")).strip()
            else:
                left, right = str(c), ""
            if left:
                state.conflicts.append(ConflictRecord(left_fact=left, right_fact=right))
        gap = str(think.get("next_gap", "")).strip()
        if gap and gap not in state.global_next_gaps:
            state.global_next_gaps.append(gap)

    async def _handle_search(self, state: GlobalState, action_input: Any) -> dict[str, Any]:
        queries = [str(x).strip() for x in (action_input or []) if str(x).strip()]
        if not queries:
            return {"error": "EMPTY_QUERY"}

        async def _one(q: str) -> tuple[str, list[dict[str, Any]]]:
            async with self.search_sem:
                res = await self.search_client.search(q, top_k=self.settings.search_top_k)
                return q, res

        pairs = await asyncio.gather(*[_one(q) for q in queries], return_exceptions=False)
        new_urls = 0
        for q, rows in pairs:
            for r in rows:
                url = str(r.get("url", "")).strip()
                if not url:
                    continue
                if any(x.url == url for x in state.url_pool):
                    continue
                state.url_pool.append(
                    UrlItem(
                        url=url,
                        title=str(r.get("title", "")),
                        snippet=str(r.get("snippet", "")),
                        score=self._rule_score(r, state.question),
                        source_query=q,
                    )
                )
                new_urls += 1
        state.url_pool.sort(key=lambda x: x.score, reverse=True)
        if new_urls == 0:
            err = {"error": "QUERY_STALE"}
            state.error_observations.append(err)
            return err
        return {"new_urls": new_urls, "queries": queries}

    async def _handle_read(self, state: GlobalState, action_input: Any) -> dict[str, Any]:
        requested = [str(x).strip() for x in (action_input or []) if str(x).strip()]
        if requested:
            targets = [u for u in state.url_pool if u.url in requested and not u.read_done][: self.settings.read_top_k]
        else:
            targets = [u for u in state.url_pool if not u.read_done][: self.settings.read_top_k]
        if not targets:
            return {"error": "NO_URL_TO_READ"}

        async def _read_one(item: UrlItem) -> dict[str, str]:
            async with self.read_sem:
                text = await self.reader_client.read(item.url)
                item.read_done = True
                return {"url": item.url, "title": item.title, "content": text[:12000]}

        pages = await asyncio.gather(*[_read_one(u) for u in targets], return_exceptions=False)
        target = state.global_next_gaps[-1] if state.global_next_gaps else ""
        facts = await self.summarizer.summarize(state.question, target, pages)
        added = 0
        for f in facts:
            ev = EvidenceFact(
                fact_text=f["fact_text"],
                evidence_urls=f["evidence_urls"],
                confidence=float(f.get("confidence", 0.5)),
                supports_question_part=f.get("supports_question_part", ""),
                source_round=state.round_index,
            )
            if self._upsert_fact(state, ev):
                added += 1
        return {"read_urls": len(targets), "new_facts": added}

    async def _force_answer(self, state: GlobalState) -> bool:
        if state.final_answer:
            return False
        payload = {
            "question": state.question,
            "global_facts": [asdict(x) for x in state.global_facts[:40]],
            "candidate_answers": [asdict(x) for x in state.global_candidate_answers[:20]],
            "conflicts": [asdict(x) for x in state.conflicts[:20]],
        }
        try:
            data = await self.force_agent.answer(payload)
            ans = self.validator.repair_once(data.get("final_answer", ""))
            if not self.validator.is_valid(ans, state.question):
                if state.global_candidate_answers:
                    ans = sorted(state.global_candidate_answers, key=lambda x: x.score, reverse=True)[0].value
            state.final_answer = ans
        except Exception:
            if state.global_candidate_answers:
                state.final_answer = sorted(state.global_candidate_answers, key=lambda x: x.score, reverse=True)[0].value
            else:
                state.final_answer = ""
        return True

    def _append_trace(
        self,
        state: GlobalState,
        ridx: int,
        think: dict[str, Any],
        act: str,
        act_input: Any,
        observe: dict[str, Any],
        t0: float,
        status: str,
    ) -> None:
        state.traces.append(
            RoundTrace(
                round_index=ridx,
                think=think,
                act=act,
                act_input=act_input,
                observe=observe,
                latency_ms=int((time.time() - t0) * 1000),
                status=status,
            )
        )

    def _upsert_fact(self, state: GlobalState, fact: EvidenceFact) -> bool:
        key = fact.fact_text.strip().lower()
        for i, old in enumerate(state.global_facts):
            if old.fact_text.strip().lower() == key:
                if fact.confidence > old.confidence:
                    state.global_facts[i] = fact
                return False
        state.global_facts.append(fact)
        state.confirmed_facts = sorted(state.global_facts, key=lambda x: x.confidence, reverse=True)[:60]
        return True

    def _upsert_candidate(self, state: GlobalState, value: str, ridx: int, add_score: float = 0.1) -> None:
        key = value.strip().lower()
        for c in state.global_candidate_answers:
            if c.value.strip().lower() == key:
                c.score += add_score
                if ridx not in c.source_rounds:
                    c.source_rounds.append(ridx)
                state.answer_candidates = sorted(state.global_candidate_answers, key=lambda x: x.score, reverse=True)[:20]
                return
        state.global_candidate_answers.append(AnswerCandidate(value=value, score=add_score, source_rounds=[ridx]))
        state.answer_candidates = sorted(state.global_candidate_answers, key=lambda x: x.score, reverse=True)[:20]

    @staticmethod
    def _rule_score(row: dict[str, Any], question: str) -> float:
        s = 0.0
        title = str(row.get("title", "")).lower()
        snippet = str(row.get("snippet", "")).lower()
        q = question.lower()
        for token in q.split():
            if len(token) < 4:
                continue
            if token in title:
                s += 0.8
            if token in snippet:
                s += 0.4
        return s

    def _result(self, state: GlobalState, forced: bool) -> dict[str, Any]:
        return {
            "answer": self.validator.repair_once(state.final_answer),
            "forced": forced,
            "trace_id": state.trace_id,
            "rounds": len(state.traces),
            "remaining_seconds": state.remaining_seconds(),
            "trace_path": self.logger.path,
            "state": state.to_dict(),
        }

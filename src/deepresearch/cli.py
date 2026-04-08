from __future__ import annotations

import argparse
import asyncio
import json
import os
import uuid

from .agents.force_answer_agent import ForceAnswerAgent
from .agents.react_planner_agent import ReactPlannerAgent
from .agents.web_summarizer_agent import WebSummarizerAgent
from .cache.cache_store import CacheStore
from .config.settings import load_settings
from .eval.evaluator import Evaluator
from .logging.json_logger import JsonLogger
from .orchestrator.react_orchestrator import ReactOrchestrator
from .tools.llm_client import LlmClient
from .tools.reader_client import ReaderClient
from .tools.search_client import SearchClient
from .validation.answer_validator import AnswerValidator


def _read_prompt(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def build_orchestrator(output_dir: str, question_id: str = "") -> ReactOrchestrator:
    settings = load_settings()
    cache = CacheStore(settings.cache_dir, settings.cache_query_ttl_s, settings.cache_url_ttl_s)
    llm = LlmClient(
        api_base=settings.llm_api_base,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        timeout_s=settings.llm_timeout_s,
    )
    planner = ReactPlannerAgent(llm, _read_prompt("prompts/react_planner.md"))
    summarizer = WebSummarizerAgent(llm, _read_prompt("prompts/web_summarizer.md"))
    force_agent = ForceAnswerAgent(llm, _read_prompt("prompts/force_answer.md"))
    search_client = SearchClient(settings.tavily_api_key, settings.serper_api_key, cache)
    reader_client = ReaderClient(settings.jina_api_key, cache)
    logger = JsonLogger(output_dir=output_dir, trace_id=str(uuid.uuid4()), question_id=question_id)
    return ReactOrchestrator(
        settings=settings,
        planner=planner,
        summarizer=summarizer,
        force_agent=force_agent,
        search_client=search_client,
        reader_client=reader_client,
        validator=AnswerValidator(),
        logger=logger,
    )


async def main_async() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--question", type=str, default="")
    parser.add_argument("--dataset", type=str, default="")
    parser.add_argument("--sample-size", type=int, default=0)
    parser.add_argument("--sample-seed", type=int, default=42)
    parser.add_argument("--ids", type=str, default="")
    parser.add_argument("--output-dir", type=str, default="outputs")
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)
    if args.question:
        orchestrator = build_orchestrator(args.output_dir, question_id="single")
        out = await orchestrator.run(args.question)
        print(out.get("answer", ""))
        print(json.dumps({"trace_id": out.get("trace_id"), "trace_path": out.get("trace_path")}, ensure_ascii=False))
        return

    if args.dataset:
        orchestrator = build_orchestrator(args.output_dir, question_id="batch")
        evaluator = Evaluator(orchestrator, args.output_dir)
        ids = [int(x) for x in args.ids.split(",") if x.strip()] if args.ids else None
        result = await evaluator.run_dataset(
            args.dataset,
            sample_size=args.sample_size if args.sample_size > 0 else None,
            sample_seed=args.sample_seed,
            ids=ids,
        )
        print(json.dumps(result["metrics"], ensure_ascii=False))
        return

    raise SystemExit("请使用 --question 或 --dataset")


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()

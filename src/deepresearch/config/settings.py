from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class Settings:
    llm_api_base: str = os.getenv("LLM_API_BASE", "https://api.openai.com/v1")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "gpt-4o-mini")
    llm_timeout_s: int = int(os.getenv("LLM_TIMEOUT_S", "60"))

    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "")
    serper_api_key: str = os.getenv("SERPER_API_KEY", "")
    jina_api_key: str = os.getenv("JINA_API_KEY", "")

    timeout_seconds: int = int(os.getenv("TIMEOUT_SECONDS", "600"))
    force_answer_left_seconds: int = int(os.getenv("FORCE_ANSWER_LEFT_SECONDS", "60"))
    max_rounds: int = int(os.getenv("MAX_ROUNDS", "10"))

    search_top_k: int = int(os.getenv("SEARCH_TOP_K", "8"))
    read_top_k: int = int(os.getenv("READ_TOP_K", "5"))
    search_concurrency: int = int(os.getenv("SEARCH_CONCURRENCY", "4"))
    read_concurrency: int = int(os.getenv("READ_CONCURRENCY", "4"))
    summarize_concurrency: int = int(os.getenv("SUMMARIZE_CONCURRENCY", "3"))

    cache_dir: str = os.getenv("CACHE_DIR", ".cache/deepresearch")
    cache_query_ttl_s: int = int(os.getenv("CACHE_QUERY_TTL_S", str(12 * 3600)))
    cache_url_ttl_s: int = int(os.getenv("CACHE_URL_TTL_S", str(24 * 3600)))

    output_dir: str = os.getenv("OUTPUT_DIR", "outputs")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")


def load_settings() -> Settings:
    return Settings()

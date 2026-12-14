"""Клієнт LLM: OpenAI або OpenAI-сумісний endpoint (OpenRouter)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

ROOT = Path(__file__).resolve().parent
OPENROUTER_URL = "https://openrouter.ai/api/v1"


def _credentials() -> tuple[str, str | None, str]:
    """Ключ, base_url і модель. .env цього проєкту перекриває змінні процесу."""
    load_dotenv(ROOT / ".env", override=True)
    openai_key = os.getenv("OPENAI_API_KEY") or ""
    router_key = os.getenv("OPENROUTER_API_KEY") or ""
    explicit_base = os.getenv("OPENAI_BASE_URL") or None
    model = os.getenv("OPENAI_MODEL", "gpt-4.1")

    if openai_key and not openai_key.startswith("sk-or-"):
        return openai_key, explicit_base, model

    if openai_key.startswith("sk-or-") or router_key:
        key = openai_key or router_key
        if "/" not in model:
            model = f"openai/{model}"
        return key, explicit_base or OPENROUTER_URL, model

    raise RuntimeError(
        "Не задано OPENAI_API_KEY або OPENROUTER_API_KEY. "
        "Скопіюйте .env.example у .env і впишіть ключ."
    )


def model_name() -> str:
    return _credentials()[2]


def default_llm() -> BaseChatModel:
    """temperature=0, щоб вибір tool повторювався між запусками."""
    key, url, model = _credentials()
    return ChatOpenAI(
        model=model,
        api_key=key,
        base_url=url,
        temperature=0,
        timeout=60,
        max_retries=2,
    )

"""Centralized LLM call. Single choke-point so swapping providers means
editing one function.

Default provider: Google Gemini via the unified `google-genai` SDK
(NOT the deprecated `google-generativeai`). When `LLM_PROVIDER=groq`
is set in the environment, calls are routed through `groq_adapter.call_groq`
instead — same input/output shape, no runner changes needed.

Clients are created lazily so the module imports cheaply in tests / CI
without any API key set.
"""
from __future__ import annotations

import os

from google import genai
from google.genai import types

from .. import config
from .groq_adapter import call_groq

_client: genai.Client | None = None


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY missing. Copy .env.example to .env and fill it in."
            )
        _client = genai.Client(api_key=api_key)
    return _client


def _resolve_model(model: str) -> str:
    """If we're in groq mode but the caller passed a Gemini model name,
    swap to the configured Groq model.
    """
    if config.LLM_PROVIDER == "groq" and model.startswith("gemini"):
        return config.GROQ_MODEL_PRIMARY
    return model


def call_llm(
    system_instruction: str,
    contents: list,
    tools: list,
    model: str = "gemini-2.5-flash",
    max_tokens: int = 2048,
):
    """Single LLM call. `contents` is a list of `types.Content`; `tools`
    is a list of `types.Tool` (one per turn, holding multiple FunctionDeclarations).
    """
    if config.LLM_PROVIDER == "groq":
        return call_groq(
            system_instruction=system_instruction,
            contents=contents,
            tools=tools,
            model=_resolve_model(model),
            max_tokens=max_tokens,
        )

    cfg = types.GenerateContentConfig(
        system_instruction=system_instruction,
        tools=tools,
        tool_config=types.ToolConfig(
            function_calling_config=types.FunctionCallingConfig(mode="AUTO")
        ),
        max_output_tokens=max_tokens,
        temperature=0.0,
    )
    return _get_client().models.generate_content(
        model=model,
        contents=contents,
        config=cfg,
    )

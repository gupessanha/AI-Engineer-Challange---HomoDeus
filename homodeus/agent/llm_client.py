"""Centralized LLM call. Single choke-point so swapping providers means
editing one function.

Uses the unified `google-genai` SDK (NOT the deprecated
`google-generativeai`). The client is created lazily on first call so the
module can be imported in tests / CI without `GEMINI_API_KEY` being set.
"""
from __future__ import annotations

import os

from google import genai
from google.genai import types

from .. import config as _project_config  # noqa: F401  -- triggers .env load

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


def call_llm(
    system_instruction: str,
    contents: list,
    tools: list,
    model: str = "gemini-2.5-flash",
    max_tokens: int = 2048,
):
    """Single Gemini call. `contents` is a list of `types.Content`; `tools`
    is a list of `types.Tool` (one per turn, holding multiple FunctionDeclarations).
    """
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

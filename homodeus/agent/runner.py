"""HomoDeus agent runner.

Multi-turn conversational loop with:
    - Gemini function calling (google-genai SDK)
    - Per-turn tool budget (D5)
    - Hash-based loop detection on search queries (D5)
    - Sha256[:12] prompt hash for eval traceability (D11.B)
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from google.genai import types

from .. import config
from ..tools.date import get_current_date
from ..tools.fetch import fetch_url
from ..tools.lookup_ct import lookup_codigo_trabalho
from ..tools.search import search_official_sources
from .budget import TurnBudget
from .llm_client import call_llm
from .loop_detection import LoopDetector
from .tool_definitions import ALL_TOOLS

DEFAULT_MODEL = config.GEMINI_MODEL_PRIMARY
MAX_ITERATIONS = 15
MAX_TOOL_CALLS_PER_TURN = 10


@dataclass
class AgentResponse:
    text: str
    tool_calls: list[dict] = field(default_factory=list)
    prompt_hash: str = ""
    budget_remaining: int = 0


class HomoDeusAgent:
    def __init__(
        self,
        system_prompt_path: str,
        model: str = DEFAULT_MODEL,
    ):
        self.system_prompt = Path(system_prompt_path).read_text(encoding="utf-8")
        self.prompt_hash = hashlib.sha256(self.system_prompt.encode()).hexdigest()[:12]
        self.model = model
        self.contents: list = []

    def chat(self, user_message: str) -> AgentResponse:
        budget = TurnBudget(max_calls=MAX_TOOL_CALLS_PER_TURN)
        loop_detector = LoopDetector()
        tool_calls_log: list[dict] = []

        self.contents.append(
            types.Content(role="user", parts=[types.Part.from_text(text=user_message)])
        )

        for _ in range(MAX_ITERATIONS):
            response = call_llm(
                system_instruction=self.system_prompt,
                contents=self.contents,
                tools=ALL_TOOLS,
                model=self.model,
            )

            candidate = response.candidates[0]
            self.contents.append(candidate.content)

            function_calls = response.function_calls or []

            if not function_calls:
                return AgentResponse(
                    text=self._extract_text(candidate),
                    tool_calls=tool_calls_log,
                    prompt_hash=self.prompt_hash,
                    budget_remaining=budget.remaining(),
                )

            function_response_parts = []
            for fc in function_calls:
                if not budget.consume():
                    function_response_parts.append(
                        types.Part.from_function_response(
                            name=fc.name,
                            response={
                                "status": "infra_error",
                                "error_message": "Budget de 10 tool calls excedido.",
                            },
                        )
                    )
                    tool_calls_log.append(
                        {
                            "name": fc.name,
                            "input": dict(fc.args) if fc.args else {},
                            "result_status": "infra_error",
                            "note": "budget exceeded",
                        }
                    )
                    continue

                args = dict(fc.args) if fc.args else {}
                result = self._execute_tool(fc.name, args)

                if (
                    fc.name == "search_official_sources"
                    and result.get("status") == "ok"
                ):
                    top_urls = [r["url"] for r in result.get("results", [])[:3]]
                    if loop_detector.check_and_record(args.get("query", ""), top_urls):
                        result = {
                            "status": "empty",
                            "error_message": "Loop detectado: query repetida.",
                            "results": [],
                        }

                tool_calls_log.append(
                    {
                        "name": fc.name,
                        "input": args,
                        "result_status": result.get("status"),
                    }
                )

                function_response_parts.append(
                    types.Part.from_function_response(name=fc.name, response=result)
                )

            self.contents.append(
                types.Content(role="user", parts=function_response_parts)
            )

        return AgentResponse(
            text="[erro: max iterations excedido sem stop]",
            tool_calls=tool_calls_log,
            prompt_hash=self.prompt_hash,
            budget_remaining=budget.remaining(),
        )

    def _execute_tool(self, name: str, args: dict) -> dict:
        if name == "lookup_codigo_trabalho":
            return lookup_codigo_trabalho(**args).model_dump()
        if name == "search_official_sources":
            return search_official_sources(**args).model_dump()
        if name == "fetch_url":
            return fetch_url(**args).model_dump()
        if name == "get_current_date":
            return {"status": "ok", "date": get_current_date()}
        return {"status": "infra_error", "error_message": f"Unknown tool: {name}"}

    def _extract_text(self, candidate) -> str:
        if not candidate.content or not candidate.content.parts:
            return "[no text]"
        texts = [
            p.text
            for p in candidate.content.parts
            if hasattr(p, "text") and p.text
        ]
        return "\n".join(texts) if texts else "[no text]"

    def reset(self) -> None:
        self.contents = []

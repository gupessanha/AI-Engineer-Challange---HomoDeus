"""Groq adapter — translates google-genai-shaped I/O to Groq's OpenAI-style
chat-completions API and back.

Why this layer exists:
    The runner is written against the google-genai SDK (`types.Content`,
    `types.Tool`, `types.Part.from_function_response`, `response.function_calls`).
    When the user picks `LLM_PROVIDER=groq` to bypass an exhausted Gemini
    quota, we shouldn't have to fork the runner. This module presents a
    `call_groq(...)` that:

      - Accepts the same (system_instruction, contents, tools, model, max_tokens).
      - Translates `contents` (list[types.Content]) → OpenAI messages.
      - Translates `tools` (list[types.Tool]) → OpenAI tools.
      - Calls Groq.
      - Translates the response back into a SimpleNamespace with the same
        attributes the runner already reads (`.candidates[0].content`,
        `.function_calls`).

Tool-call IDs:
    Gemini doesn't track per-call IDs; OpenAI does. We synthesize fresh
    IDs each call by walking history in order, generating an ID for every
    function_call we see, then matching to the immediately following
    function_response parts by position.

Tool-call recovery (Llama quirk):
    Llama 3.x on Groq sometimes emits tool calls in the Llama-template
    syntax (`<function=name {json}></function>`) instead of the structured
    `tool_calls` field. Groq's validator then rejects the response with
    `code=tool_use_failed`. We catch that and parse the `failed_generation`
    field manually so the runner sees a normal function_call.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from types import SimpleNamespace

from google.genai import types
from groq import BadRequestError, Groq

_GENAI_TYPE_MAP = {
    types.Type.STRING: "string",
    types.Type.INTEGER: "integer",
    types.Type.NUMBER: "number",
    types.Type.BOOLEAN: "boolean",
    types.Type.OBJECT: "object",
    types.Type.ARRAY: "array",
}

_groq_client: Groq | None = None


def _get_groq_client() -> Groq:
    global _groq_client
    if _groq_client is None:
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GROQ_API_KEY missing. Required when LLM_PROVIDER=groq."
            )
        _groq_client = Groq(api_key=api_key)
    return _groq_client


def _schema_to_json(schema) -> dict:
    """Convert a `types.Schema` to a JSON schema dict for OpenAI tools."""
    if schema is None:
        return {"type": "object", "properties": {}}
    out: dict = {}
    if schema.type is not None:
        out["type"] = _GENAI_TYPE_MAP.get(schema.type, "string")
    if getattr(schema, "description", None):
        out["description"] = schema.description
    if getattr(schema, "properties", None):
        out["properties"] = {
            k: _schema_to_json(v) for k, v in schema.properties.items()
        }
    if getattr(schema, "required", None):
        out["required"] = list(schema.required)
    if out.get("type") == "object" and "properties" not in out:
        out["properties"] = {}
    return out


def _tools_to_openai(tools: list) -> list[dict]:
    out: list[dict] = []
    for tool in tools or []:
        for fd in tool.function_declarations or []:
            out.append(
                {
                    "type": "function",
                    "function": {
                        "name": fd.name,
                        "description": fd.description or "",
                        "parameters": _schema_to_json(fd.parameters),
                    },
                }
            )
    return out


def _new_call_id() -> str:
    return f"call_{uuid.uuid4().hex[:12]}"


def _contents_to_messages(system_instruction: str, contents: list) -> list[dict]:
    """Walk history, build OpenAI messages, synthesize tool_call_ids."""
    messages: list[dict] = [{"role": "system", "content": system_instruction}]
    pending_ids: list[str] = []  # IDs from the most recent assistant turn

    for content in contents:
        role = getattr(content, "role", None)
        parts = list(getattr(content, "parts", None) or [])

        if role == "user":
            response_parts = [
                p for p in parts if getattr(p, "function_response", None) is not None
            ]
            text_parts = [
                p.text for p in parts
                if getattr(p, "text", None) and getattr(p, "function_response", None) is None
            ]

            if response_parts:
                for i, rp in enumerate(response_parts):
                    fr = rp.function_response
                    name = getattr(fr, "name", "") or ""
                    payload = getattr(fr, "response", None) or {}
                    if not isinstance(payload, dict):
                        payload = dict(payload) if payload else {}
                    tool_call_id = (
                        pending_ids[i] if i < len(pending_ids) else _new_call_id()
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call_id,
                            "name": name,
                            "content": json.dumps(payload, ensure_ascii=False),
                        }
                    )
                pending_ids = []
            elif text_parts:
                messages.append({"role": "user", "content": "\n".join(text_parts)})

        elif role == "model":
            text_parts: list[str] = []
            tool_calls: list[dict] = []
            for p in parts:
                fc = getattr(p, "function_call", None)
                if fc is not None:
                    args = dict(fc.args) if getattr(fc, "args", None) else {}
                    tool_call_id = _new_call_id()
                    pending_ids.append(tool_call_id)
                    tool_calls.append(
                        {
                            "id": tool_call_id,
                            "type": "function",
                            "function": {
                                "name": fc.name,
                                "arguments": json.dumps(args, ensure_ascii=False),
                            },
                        }
                    )
                elif getattr(p, "text", None):
                    text_parts.append(p.text)

            msg: dict = {"role": "assistant"}
            if text_parts:
                msg["content"] = "\n".join(text_parts)
            else:
                msg["content"] = None
            if tool_calls:
                msg["tool_calls"] = tool_calls
            messages.append(msg)

    return messages


def _groq_response_to_genai(completion) -> SimpleNamespace:
    """Build a google-genai-shaped response from a Groq ChatCompletion."""
    choice = completion.choices[0]
    msg = choice.message

    parts: list = []
    fcs: list = []

    for tc in msg.tool_calls or []:
        args_str = tc.function.arguments
        try:
            args = json.loads(args_str) if args_str else {}
        except json.JSONDecodeError:
            args = {}
        parts.append(types.Part.from_function_call(name=tc.function.name, args=args))
        fcs.append(SimpleNamespace(name=tc.function.name, args=args))

    if msg.content:
        parts.append(types.Part.from_text(text=msg.content))

    if not parts:
        parts.append(types.Part.from_text(text=""))

    content = types.Content(role="model", parts=parts)
    candidate = SimpleNamespace(content=content)
    return SimpleNamespace(candidates=[candidate], function_calls=fcs)


_LLAMA_TOOL_RE = re.compile(
    r"<function\s*=\s*([\w\-]+)\s+(\{.*?\})\s*>",
    re.DOTALL,
)


def _coerce_arg(v):
    """Llama sometimes wraps numeric args as strings (e.g. top_k='5')."""
    if isinstance(v, str) and v.lstrip("-").isdigit():
        try:
            return int(v)
        except ValueError:
            return v
    return v


def _recover_from_failed_tool_call(error: BadRequestError):
    """Parse `failed_generation` and synthesize a structured tool call.

    Returns a google-genai-shaped response if recovery succeeded, else None.
    """
    body = getattr(error, "body", None) or {}
    if not isinstance(body, dict):
        return None
    err = body.get("error") or {}
    if err.get("code") != "tool_use_failed":
        return None
    failed = err.get("failed_generation") or ""
    m = _LLAMA_TOOL_RE.search(failed)
    if not m:
        return None
    name = m.group(1)
    args_str = m.group(2)
    try:
        args = json.loads(args_str)
    except json.JSONDecodeError:
        return None
    if not isinstance(args, dict):
        return None
    args = {k: _coerce_arg(v) for k, v in args.items()}

    parts = [types.Part.from_function_call(name=name, args=args)]
    fcs = [SimpleNamespace(name=name, args=args)]
    content = types.Content(role="model", parts=parts)
    candidate = SimpleNamespace(content=content)
    return SimpleNamespace(candidates=[candidate], function_calls=fcs)


def call_groq(
    system_instruction: str,
    contents: list,
    tools: list,
    model: str,
    max_tokens: int = 2048,
):
    """Drop-in replacement for `call_llm` when LLM_PROVIDER=groq."""
    messages = _contents_to_messages(system_instruction, contents)
    openai_tools = _tools_to_openai(tools)

    kwargs: dict = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.0,
    }
    if openai_tools:
        kwargs["tools"] = openai_tools
        kwargs["tool_choice"] = "auto"

    try:
        completion = _get_groq_client().chat.completions.create(**kwargs)
    except BadRequestError as e:
        recovered = _recover_from_failed_tool_call(e)
        if recovered is not None:
            return recovered
        raise
    return _groq_response_to_genai(completion)


def call_groq_json(prompt: str, model: str, max_tokens: int = 512) -> str:
    """Single-shot JSON-mode completion for the LLM-as-judge use case."""
    completion = _get_groq_client().chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        max_tokens=max_tokens,
        temperature=0.0,
    )
    return completion.choices[0].message.content or "{}"

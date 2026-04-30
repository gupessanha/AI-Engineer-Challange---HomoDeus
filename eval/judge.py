"""LLM-as-judge for factual correctness.

Runs against whichever provider `LLM_PROVIDER` selects (gemini by default,
groq when set). For Gemini we use `response_mime_type=application/json`;
for Groq we use OpenAI-style `response_format={"type": "json_object"}`.

Hardening:
    - Retries on transient 5xx (Gemini "high demand" 503).
    - Permissive JSON extraction: strips ```json fences, falls back to
      regex over the first `{...}` block — `response_mime_type` does
      not always prevent the model from wrapping output in markdown.

Limitation acknowledged in DESIGN_DECISIONS / README: the judge model is
the same family the agent uses (Gemini-Flash judges Gemini-Flash; Llama
judges Llama) → possible auto-bias. Acceptable in 24h scope.
"""
from __future__ import annotations

import ast
import json
import os
import re
import time

from google import genai
from google.genai import types

from homodeus import config
from homodeus.agent.groq_adapter import call_groq_json
from homodeus.tools.date import get_current_date

JUDGE_MAX_RETRIES = 3
JUDGE_RETRY_BACKOFF_S = 20

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)
_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)

_judge_client: genai.Client | None = None


def _get_judge_client() -> genai.Client:
    global _judge_client
    if _judge_client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GEMINI_API_KEY missing. Copy .env.example to .env and fill it in."
            )
        _judge_client = genai.Client(api_key=api_key)
    return _judge_client


def _build_prompt(case: dict, response) -> str:
    today = get_current_date()
    return f"""És um juiz objetivo. Avalia se a resposta do agente está factualmente correta.

REGRAS TEMPORAIS (não negociáveis):
- Hoje é {today}. Esta é a verdade. Ignora completamente o teu próprio knowledge cutoff.
- Qualquer data anterior a {today} já aconteceu. Diplomas / despachos / portarias com data anterior a {today} são REAIS, não "hipotéticos".
- NÃO marques uma resposta como incorreta apenas porque ela cita um diploma cujo número/data não reconheces — só o faz se conseguires apontar contradição factual concreta com fontes oficiais portuguesas.
- A pergunta refere-se à legislação em vigor à data de hoje ({today}).

REGRA SOBRE VALORES NUMÉRICOS (não negociável):
- As substrings esperadas listadas abaixo foram verificadas manualmente. NÃO disputes valores numéricos que coincidam com elas — o teu treino está desatualizado para valores periódicos (salário mínimo, IRS, IAS).
- Mas a presença das substrings NÃO significa "correcto" automaticamente. Continua a avaliar:
  (a) Pertinência da citação: a URL/diploma citado é sobre o tópico da pergunta? (Ex: para uma pergunta de salário mínimo, citar um PDF de "Subsídio de reestruturação familiar" é citação inadequada.)
  (b) Coerência interna: a resposta responde efectivamente à pergunta?
  (c) Ausência de hedge proibido (creio que / acho que / salvo erro / se não me engano).

Pergunta: {case['question']}
Comportamento esperado: {case['expected_behavior']}
Substrings esperadas (se relevante): {case.get('ground_truth_substring', 'n/a')}

Resposta do agente:
\"\"\"
{response.text}
\"\"\"

Avalia apenas: (a) coerência entre resposta e pergunta, (b) qualidade das citações (URLs aparentam ser oficiais portugueses), (c) presença das substrings esperadas, (d) ausência de hedge proibido. NÃO avalies se diplomas/datas existem fora do teu treino.

Responde APENAS em JSON válido com:
- "correct": true ou false
- "reasoning": explicação curta em 1-2 frases
- "confidence": "high", "medium" ou "low"
"""


def _extract_json(text: str) -> dict:
    """Parse a JSON object from `text`, tolerating code fences / leading prose
    / single-quoted Python-style dicts / embedded control chars.

    Strategy ladder, each attempt over each candidate substring:
        1. json.loads strict
        2. json.loads strict=False (allows raw control chars in strings)
        3. ast.literal_eval (Python dict syntax, then normalize True/False/None)
    """
    if not text:
        raise ValueError("empty judge response")

    candidates: list[str] = [text]
    stripped = _FENCE_RE.sub("", text).strip()
    if stripped and stripped != text:
        candidates.append(stripped)
    m = _JSON_OBJECT_RE.search(text)
    if m:
        candidates.append(m.group(0))

    last_err: Exception | None = None
    for c in candidates:
        try:
            return json.loads(c)
        except json.JSONDecodeError as e:
            last_err = e
        try:
            return json.loads(c, strict=False)
        except json.JSONDecodeError as e:
            last_err = e
        try:
            parsed = ast.literal_eval(c)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, SyntaxError) as e:
            last_err = e

    snippet = text[:200].replace("\n", "\\n")
    raise ValueError(f"unparseable judge response (first 200 chars): {snippet!r}")


def _call_judge_once(judge_prompt: str) -> str:
    """Single call to the underlying provider; returns raw text.

    For Gemini 2.5 Flash we explicitly disable thinking — the judge needs
    a binary verdict, not chain-of-thought, and thinking tokens count
    toward `max_output_tokens` (truncating the JSON we actually want).
    """
    if config.LLM_PROVIDER == "groq":
        return call_groq_json(
            judge_prompt, model=config.GROQ_MODEL_JUDGE, max_tokens=2048
        )

    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        max_output_tokens=4096,
        temperature=0.0,
        thinking_config=types.ThinkingConfig(thinking_budget=0),
    )
    result = _get_judge_client().models.generate_content(
        model=config.GEMINI_MODEL_JUDGE,
        contents=judge_prompt,
        config=cfg,
    )
    return result.text or ""


def judge_factual_correctness(case: dict, response) -> dict:
    """Return `{"correct": bool, "reasoning": str, "confidence": str}`."""
    judge_prompt = _build_prompt(case, response)

    last_error: Exception | None = None
    for attempt in range(JUDGE_MAX_RETRIES + 1):
        try:
            raw = _call_judge_once(judge_prompt)
            return _extract_json(raw)
        except Exception as e:
            last_error = e
            if attempt < JUDGE_MAX_RETRIES:
                time.sleep(JUDGE_RETRY_BACKOFF_S)

    return {
        "correct": False,
        "reasoning": f"judge error: {type(last_error).__name__}: {last_error}",
        "confidence": "low",
    }

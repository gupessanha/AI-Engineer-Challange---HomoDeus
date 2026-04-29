"""Phase 2 unit tests.

Pure-unit coverage for TurnBudget and LoopDetector. For HomoDeusAgent,
we mock `call_llm` and the tool functions so no network or API key is
needed. These tests should run in <1s.
"""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

from homodeus.agent.budget import TurnBudget
from homodeus.agent.loop_detection import LoopDetector


# ─── TurnBudget ─────────────────────────────────────────────────────────────

class TestTurnBudget:
    def test_initial_remaining(self):
        b = TurnBudget(max_calls=3)
        assert b.remaining() == 3

    def test_default_max_is_10(self):
        b = TurnBudget()
        assert b.max_calls == 10
        assert b.remaining() == 10

    def test_consume_within_limit_returns_true(self):
        b = TurnBudget(max_calls=2)
        assert b.consume() is True
        assert b.consume() is True
        assert b.remaining() == 0

    def test_consume_over_limit_returns_false(self):
        b = TurnBudget(max_calls=1)
        assert b.consume() is True
        assert b.consume() is False

    def test_remaining_floors_at_zero(self):
        b = TurnBudget(max_calls=1)
        for _ in range(5):
            b.consume()
        assert b.remaining() == 0


# ─── LoopDetector ───────────────────────────────────────────────────────────

class TestLoopDetector:
    def test_first_call_not_loop(self):
        d = LoopDetector()
        assert d.check_and_record("férias", ["a", "b", "c"]) is False

    def test_second_identical_call_is_loop(self):
        d = LoopDetector()
        d.check_and_record("férias", ["a", "b", "c"])
        assert d.check_and_record("férias", ["a", "b", "c"]) is True

    def test_normalizes_case_and_whitespace(self):
        d = LoopDetector()
        d.check_and_record("  Férias  ", ["a", "b", "c"])
        assert d.check_and_record("férias", ["a", "b", "c"]) is True

    def test_url_order_does_not_matter(self):
        d = LoopDetector()
        d.check_and_record("q", ["c", "a", "b"])
        assert d.check_and_record("q", ["a", "b", "c"]) is True

    def test_only_first_three_urls_count(self):
        d = LoopDetector()
        d.check_and_record("q", ["a", "b", "c", "d"])
        assert d.check_and_record("q", ["a", "b", "c", "z"]) is True

    def test_different_query_not_loop(self):
        d = LoopDetector()
        d.check_and_record("férias", ["a", "b", "c"])
        assert d.check_and_record("subsídio", ["a", "b", "c"]) is False

    def test_different_urls_not_loop(self):
        d = LoopDetector()
        d.check_and_record("q", ["a", "b", "c"])
        assert d.check_and_record("q", ["x", "y", "z"]) is False


# ─── HomoDeusAgent (mocked LLM) ─────────────────────────────────────────────

def _fake_text_response(text: str):
    text_part = SimpleNamespace(text=text)
    content = SimpleNamespace(role="model", parts=[text_part])
    candidate = SimpleNamespace(content=content)
    return SimpleNamespace(candidates=[candidate], function_calls=[])


def _fake_tool_call_response(name: str, args: dict):
    fc = SimpleNamespace(name=name, args=args)
    content = SimpleNamespace(role="model", parts=[])
    candidate = SimpleNamespace(content=content)
    return SimpleNamespace(candidates=[candidate], function_calls=[fc])


@pytest.fixture
def tmp_prompt(tmp_path):
    p = tmp_path / "prompt.txt"
    p.write_text("Sou um agente de teste — system prompt mínimo.", encoding="utf-8")
    return str(p)


class TestHomoDeusAgent:
    def test_prompt_hash_is_12_char_hex(self, tmp_prompt):
        from homodeus.agent.runner import HomoDeusAgent

        a = HomoDeusAgent(system_prompt_path=tmp_prompt)
        prompt_text = open(tmp_prompt, encoding="utf-8").read()
        expected = hashlib.sha256(prompt_text.encode()).hexdigest()[:12]
        assert a.prompt_hash == expected
        assert len(a.prompt_hash) == 12

    def test_meta_conversation_zero_tool_calls(self, monkeypatch, tmp_prompt):
        from homodeus.agent import runner

        def fake_call_llm(**kwargs):
            return _fake_text_response("Olá! Como posso ajudar?")

        monkeypatch.setattr(runner, "call_llm", fake_call_llm)

        a = runner.HomoDeusAgent(system_prompt_path=tmp_prompt)
        resp = a.chat("Olá")
        assert resp.tool_calls == []
        assert "ajudar" in resp.text.lower() or "olá" in resp.text.lower()
        assert resp.budget_remaining == 10
        assert resp.prompt_hash == a.prompt_hash

    def test_single_tool_call_then_text(self, monkeypatch, tmp_prompt):
        from homodeus.agent import runner

        responses = [
            _fake_tool_call_response("get_current_date", {}),
            _fake_text_response("Hoje é 2026-04-29."),
        ]

        def fake_call_llm(**kwargs):
            return responses.pop(0)

        monkeypatch.setattr(runner, "call_llm", fake_call_llm)
        monkeypatch.setattr(runner, "get_current_date", lambda: "2026-04-29")

        a = runner.HomoDeusAgent(system_prompt_path=tmp_prompt)
        resp = a.chat("Que dia é hoje?")

        assert len(resp.tool_calls) == 1
        assert resp.tool_calls[0]["name"] == "get_current_date"
        assert resp.tool_calls[0]["result_status"] == "ok"
        assert resp.budget_remaining == 9
        assert "2026" in resp.text

    def test_lookup_ct_routing(self, monkeypatch, tmp_prompt):
        """When the (mocked) LLM picks lookup_codigo_trabalho, runner dispatches it."""
        from homodeus.agent import runner
        from homodeus.tools.schemas import LookupResponse, LookupResult

        responses = [
            _fake_tool_call_response("lookup_codigo_trabalho", {"query": "férias"}),
            _fake_text_response("22 dias úteis. [Fonte: https://diariodarepublica.pt/]"),
        ]
        fake_lookup = LookupResponse(
            status="ok",
            results=[
                LookupResult(
                    article_number="238.º",
                    article_title="Duração do período de férias",
                    text="O período anual de férias tem a duração mínima de 22 dias úteis.",
                    cite_url="https://diariodarepublica.pt/dr/x/artigo-238",
                    score=18.35,
                )
            ],
        )

        monkeypatch.setattr(runner, "call_llm", lambda **kw: responses.pop(0))
        monkeypatch.setattr(runner, "lookup_codigo_trabalho", lambda **kw: fake_lookup)

        a = runner.HomoDeusAgent(system_prompt_path=tmp_prompt)
        resp = a.chat("A quantos dias de férias tenho direito?")

        assert [tc["name"] for tc in resp.tool_calls] == ["lookup_codigo_trabalho"]
        assert resp.tool_calls[0]["result_status"] == "ok"

    def test_search_routing_not_lookup(self, monkeypatch, tmp_prompt):
        """For TSU-type questions the LLM should pick search; runner respects that."""
        from homodeus.agent import runner
        from homodeus.tools.schemas import SearchResponse, SearchResult

        responses = [
            _fake_tool_call_response(
                "search_official_sources", {"query": "TSU taxa contribuição"}
            ),
            _fake_text_response("23,75% empregador, 11% trabalhador."),
        ]
        fake_search = SearchResponse(
            status="ok",
            results=[
                SearchResult(
                    url="https://diariodarepublica.pt/x",
                    title="t",
                    snippet="s",
                    tier=1,
                ),
            ],
        )

        monkeypatch.setattr(runner, "call_llm", lambda **kw: responses.pop(0))
        monkeypatch.setattr(runner, "search_official_sources", lambda **kw: fake_search)

        a = runner.HomoDeusAgent(system_prompt_path=tmp_prompt)
        resp = a.chat("Qual a TSU?")

        assert [tc["name"] for tc in resp.tool_calls] == ["search_official_sources"]
        # lookup_codigo_trabalho was never called
        assert "lookup_codigo_trabalho" not in {tc["name"] for tc in resp.tool_calls}

    def test_loop_detection_overrides_second_search(self, monkeypatch, tmp_prompt):
        """Two identical search calls in one turn → second is forced to status=empty."""
        from homodeus.agent import runner
        from homodeus.tools.schemas import SearchResponse, SearchResult

        responses = [
            _fake_tool_call_response(
                "search_official_sources", {"query": "salário mínimo"}
            ),
            _fake_tool_call_response(
                "search_official_sources", {"query": "salário mínimo"}
            ),
            _fake_text_response("Resposta final."),
        ]
        fake_search = SearchResponse(
            status="ok",
            results=[
                SearchResult(url="https://dre.pt/a", title="t", snippet="s", tier=1),
                SearchResult(url="https://dre.pt/b", title="t", snippet="s", tier=1),
                SearchResult(url="https://dre.pt/c", title="t", snippet="s", tier=1),
            ],
        )

        monkeypatch.setattr(runner, "call_llm", lambda **kw: responses.pop(0))
        monkeypatch.setattr(runner, "search_official_sources", lambda **kw: fake_search)

        a = runner.HomoDeusAgent(system_prompt_path=tmp_prompt)
        resp = a.chat("Salário mínimo?")

        search_calls = [
            tc for tc in resp.tool_calls if tc["name"] == "search_official_sources"
        ]
        assert len(search_calls) == 2
        assert search_calls[0]["result_status"] == "ok"
        assert search_calls[1]["result_status"] == "empty"

    def test_budget_exhaustion_terminates(self, monkeypatch, tmp_prompt):
        """Runaway tool calling: budget caps tool execution at 10 and we terminate."""
        from homodeus.agent import runner

        def fake_call_llm(**kwargs):
            return _fake_tool_call_response("get_current_date", {})

        monkeypatch.setattr(runner, "call_llm", fake_call_llm)
        monkeypatch.setattr(runner, "get_current_date", lambda: "2026-04-29")

        a = runner.HomoDeusAgent(system_prompt_path=tmp_prompt)
        resp = a.chat("Loop test")

        # Budget is fully consumed.
        assert resp.budget_remaining == 0
        # Either we hit max_iterations or an over-budget call was attempted.
        assert len(resp.tool_calls) >= 10

    def test_unknown_tool_returns_infra_error(self, monkeypatch, tmp_prompt):
        from homodeus.agent import runner

        responses = [
            _fake_tool_call_response("nonexistent_tool", {"foo": "bar"}),
            _fake_text_response("ok"),
        ]
        monkeypatch.setattr(runner, "call_llm", lambda **kw: responses.pop(0))

        a = runner.HomoDeusAgent(system_prompt_path=tmp_prompt)
        resp = a.chat("...")

        assert resp.tool_calls[0]["name"] == "nonexistent_tool"
        assert resp.tool_calls[0]["result_status"] == "infra_error"

    def test_reset_clears_history(self, monkeypatch, tmp_prompt):
        from homodeus.agent import runner

        monkeypatch.setattr(
            runner, "call_llm", lambda **kw: _fake_text_response("hi")
        )

        a = runner.HomoDeusAgent(system_prompt_path=tmp_prompt)
        a.chat("primeiro")
        assert len(a.contents) > 0
        a.reset()
        assert a.contents == []

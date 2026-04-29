"""Phase 1A unit tests: tier classification, date format, schema validation.

These tests do NOT touch the network — `search_official_sources` and
`fetch_url` integration is verified via the spec's manual smoke commands.
"""
from __future__ import annotations

import re

import pytest

from homodeus.tools.date import get_current_date
from homodeus.tools.schemas import (
    FetchResponse,
    LookupResponse,
    LookupResult,
    SearchResponse,
    SearchResult,
)
from homodeus.tools.tiers import classify_tier


class TestClassifyTier:
    def test_dre_legislacao_consolidada_is_tier_1(self):
        url = "https://diariodarepublica.pt/dr/legislacao-consolidada/lei/2009-34546475"
        assert classify_tier(url) == 1

    def test_dre_short_alias_is_tier_1(self):
        assert classify_tier("https://dre.pt/qualquer/path") == 1

    def test_act_subdomain_is_tier_1(self):
        assert classify_tier("https://portal.act.gov.pt/Paginas/default.aspx") == 1

    def test_finanças_subdomain_is_tier_1(self):
        assert classify_tier("https://info.portalfinancas.gov.pt/pt/index.aspx") == 1

    def test_cite_is_tier_1(self):
        assert classify_tier("https://cite.gov.pt/algo") == 1

    def test_seg_social_is_tier_1(self):
        assert classify_tier("https://www.seg-social.pt/inicio") == 1

    def test_dgsi_jurisprudence_is_tier_2(self):
        url = "https://www.dgsi.pt/jstj.nsf/qualquer-coisa"
        assert classify_tier(url) == 2

    def test_iefp_is_tier_2(self):
        assert classify_tier("https://www.iefp.pt/apoios") == 2

    def test_tribunal_constitucional_is_tier_2(self):
        assert classify_tier("https://www.tribunalconstitucional.pt/tc/acordaos") == 2

    def test_eco_sapo_is_tier_3(self):
        assert classify_tier("https://eco.sapo.pt/2024/01/01/qualquer-noticia") == 3

    def test_random_blog_is_tier_3(self):
        assert classify_tier("https://random-blog.example.com/post") == 3

    def test_malformed_url_is_tier_3(self):
        assert classify_tier("not a url at all") == 3

    def test_empty_string_is_tier_3(self):
        assert classify_tier("") == 3

    def test_url_without_host_is_tier_3(self):
        assert classify_tier("file:///tmp/foo.html") == 3

    def test_www_prefix_is_stripped(self):
        assert classify_tier("https://www.dre.pt/foo") == 1

    def test_lookalike_domain_is_tier_3(self):
        # Avoid suffix-only matches that cross domain boundaries.
        assert classify_tier("https://notdre.pt/foo") == 3
        assert classify_tier("https://fake-dgsi.pt/foo") == 3


class TestGetCurrentDate:
    def test_iso_format(self):
        out = get_current_date()
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", out)

    def test_returns_string(self):
        assert isinstance(get_current_date(), str)


class TestSchemas:
    def test_search_response_defaults(self):
        r = SearchResponse(status="empty")
        assert r.results == []
        assert r.error_message is None
        assert r.retry_after is None

    def test_search_response_rate_limited_with_retry_after(self):
        r = SearchResponse(status="rate_limited", retry_after=30)
        assert r.retry_after == 30

    def test_search_result_requires_tier(self):
        with pytest.raises(Exception):
            SearchResult(url="https://x", title="t", snippet="s")  # type: ignore[call-arg]

    def test_search_result_tier_in_range(self):
        with pytest.raises(Exception):
            SearchResult(url="https://x", title="t", snippet="s", tier=4)  # type: ignore[arg-type]

    def test_fetch_response_ok_minimum(self):
        r = FetchResponse(
            status="ok",
            url="https://diariodarepublica.pt/x",
            content="hello",
            tier=1,
        )
        assert r.status == "ok"
        assert r.tier == 1

    def test_fetch_response_not_found_no_content(self):
        r = FetchResponse(status="not_found", url="https://x.example/missing")
        assert r.content is None

    def test_lookup_response_ok_with_results(self):
        r = LookupResponse(
            status="ok",
            results=[
                LookupResult(
                    article_number="237.º",
                    article_title="Direito a férias",
                    text="O trabalhador tem direito a 22 dias úteis...",
                    cite_url="https://diariodarepublica.pt/dr/x/artigo-237",
                    score=12.34,
                )
            ],
        )
        assert r.status == "ok"
        assert len(r.results) == 1
        assert r.results[0].article_number == "237.º"

    def test_lookup_response_empty_default(self):
        r = LookupResponse(status="empty")
        assert r.results == []

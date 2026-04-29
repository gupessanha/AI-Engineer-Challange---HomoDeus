"""Tavily-backed search restricted to Portuguese official + jurisprudence domains."""
from __future__ import annotations

import time

import requests
from tavily import TavilyClient

from .. import config
from .schemas import SearchResponse, SearchResult
from .tiers import TIER_1_DOMAINS, TIER_2_DOMAINS, classify_tier

_INCLUDE_DOMAINS: list[str] = sorted(TIER_1_DOMAINS | TIER_2_DOMAINS)

_client: TavilyClient | None = None


def _get_client() -> TavilyClient:
    global _client
    if _client is None:
        _client = TavilyClient(api_key=config.require("TAVILY_API_KEY"))
    return _client


def search_official_sources(
    query: str, max_results: int = config.SEARCH_MAX_RESULTS
) -> SearchResponse:
    """Search Tavily restricted to T1/T2 PT domains; classify tier locally.

    One transparent retry with `SEARCH_RETRY_BACKOFF_S` on transient
    connection/timeout errors. HTTP 429 yields `rate_limited` with the
    `Retry-After` header (when present). Empty result list yields `empty`.
    """
    if not query or not query.strip():
        return SearchResponse(status="empty", error_message="Empty query.")

    last_error: Exception | None = None
    for attempt in range(2):
        try:
            client = _get_client()
            raw = client.search(
                query=query,
                include_domains=_INCLUDE_DOMAINS,
                max_results=max_results,
                search_depth="basic",
            )
            break
        except requests.exceptions.HTTPError as e:
            response = getattr(e, "response", None)
            if response is not None and response.status_code == 429:
                retry_after_hdr = response.headers.get("Retry-After")
                try:
                    retry_after = int(retry_after_hdr) if retry_after_hdr else None
                except ValueError:
                    retry_after = None
                return SearchResponse(
                    status="rate_limited",
                    error_message="Tavily rate limit reached.",
                    retry_after=retry_after,
                )
            last_error = e
            break
        except (requests.ConnectionError, requests.Timeout) as e:
            last_error = e
            if attempt == 0:
                time.sleep(config.SEARCH_RETRY_BACKOFF_S)
                continue
        except Exception as e:
            last_error = e
            break
    else:
        raw = None

    if last_error is not None:
        return SearchResponse(status="infra_error", error_message=str(last_error))

    items = (raw or {}).get("results") or []
    if not items:
        return SearchResponse(status="empty")

    results: list[SearchResult] = []
    for it in items:
        url = it.get("url") or ""
        if not url:
            continue
        results.append(
            SearchResult(
                url=url,
                title=it.get("title") or "",
                snippet=it.get("content") or it.get("snippet") or "",
                tier=classify_tier(url),
            )
        )

    if not results:
        return SearchResponse(status="empty")

    return SearchResponse(status="ok", results=results)

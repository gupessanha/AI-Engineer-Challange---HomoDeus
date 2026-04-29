"""Fetch a URL and extract its main textual content.

Routes by Content-Type / extension to either trafilatura (HTML) or pypdf
(PDF). Result is truncated to `FETCH_CONTENT_MAX_CHARS` chars to keep tool
output bounded for the LLM.
"""
from __future__ import annotations

import io

import requests
import trafilatura
from pypdf import PdfReader

from .. import config
from .schemas import FetchResponse
from .tiers import classify_tier

_HEADERS = {"User-Agent": "Mozilla/5.0 (HomoDeus Agent)"}


def _truncate(text: str | None) -> str | None:
    if text is None:
        return None
    if len(text) > config.FETCH_CONTENT_MAX_CHARS:
        return text[: config.FETCH_CONTENT_MAX_CHARS]
    return text


def _looks_like_pdf(url: str, content_type: str) -> bool:
    if "application/pdf" in content_type.lower():
        return True
    return url.lower().split("?", 1)[0].endswith(".pdf")


def _extract_pdf(content: bytes) -> tuple[str | None, str | None]:
    """Return (title, text) from a PDF byte string."""
    reader = PdfReader(io.BytesIO(content))
    title = None
    if reader.metadata is not None:
        title = reader.metadata.title or None
    pages_text = []
    for page in reader.pages:
        try:
            pages_text.append(page.extract_text() or "")
        except Exception:
            continue
    text = "\n".join(pages_text).strip() or None
    return title, text


def _extract_html(html: str) -> tuple[str | None, str | None]:
    """Return (title, text) from an HTML string using trafilatura."""
    extracted = trafilatura.extract(
        html,
        include_links=False,
        include_comments=False,
        favor_recall=True,
    )
    title = None
    metadata = trafilatura.extract_metadata(html)
    if metadata is not None:
        title = metadata.title or None
    return title, extracted


def fetch_url(url: str) -> FetchResponse:
    """Fetch `url` and return its main content.

    Status mapping:
        ok          → 2xx with extractable content
        not_found   → HTTP 404
        paywall     → HTTP 401/403
        infra_error → anything else (timeouts, DNS, parse errors, etc.)
    """
    if not url or not url.strip():
        return FetchResponse(
            status="infra_error", url=url, error_message="Empty URL."
        )

    tier = classify_tier(url)

    try:
        resp = requests.get(
            url,
            timeout=config.FETCH_TIMEOUT_S,
            headers=_HEADERS,
            allow_redirects=True,
        )
    except (requests.ConnectionError, requests.Timeout) as e:
        return FetchResponse(
            status="infra_error", url=url, tier=tier, error_message=str(e)
        )
    except Exception as e:
        return FetchResponse(
            status="infra_error", url=url, tier=tier, error_message=str(e)
        )

    if resp.status_code == 404:
        return FetchResponse(status="not_found", url=url, tier=tier)
    if resp.status_code in (401, 403):
        return FetchResponse(status="paywall", url=url, tier=tier)
    if not (200 <= resp.status_code < 300):
        return FetchResponse(
            status="infra_error",
            url=url,
            tier=tier,
            error_message=f"HTTP {resp.status_code}",
        )

    content_type = resp.headers.get("Content-Type", "")
    try:
        if _looks_like_pdf(url, content_type):
            title, text = _extract_pdf(resp.content)
        else:
            title, text = _extract_html(resp.text)
    except Exception as e:
        return FetchResponse(
            status="infra_error", url=url, tier=tier, error_message=f"parse: {e}"
        )

    if not text:
        return FetchResponse(
            status="infra_error",
            url=url,
            tier=tier,
            error_message="No extractable content.",
        )

    return FetchResponse(
        status="ok",
        url=url,
        title=title,
        content=_truncate(text),
        tier=tier,
    )

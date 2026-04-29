"""Domain → citation tier mapping (D3).

Tier 1: official Portuguese government sources — citable.
Tier 2: jurisprudence / supporting public bodies — citable.
Tier 3: anything else — not citable.
"""
from __future__ import annotations

from typing import Literal
from urllib.parse import urlparse

TIER_1_DOMAINS: frozenset[str] = frozenset({
    "diariodarepublica.pt",
    "dre.pt",
    "portal.act.gov.pt",
    "info.portalfinancas.gov.pt",
    "cite.gov.pt",
    "seg-social.pt",
})

TIER_2_DOMAINS: frozenset[str] = frozenset({
    "dgsi.pt",
    "iefp.pt",
    "tribunalconstitucional.pt",
})


def classify_tier(url: str) -> Literal[1, 2, 3]:
    """Return tier 1, 2, or 3 based on the URL host.

    Strips a leading `www.` and matches both exact host and any subdomain
    of a known tier domain. Anything else (including malformed URLs or
    schemes without a host) falls back to tier 3.
    """
    try:
        parsed = urlparse(url)
        host = (parsed.netloc or "").lower()
        if not host:
            return 3
        if host.startswith("www."):
            host = host[4:]
        if host in TIER_1_DOMAINS or any(host.endswith("." + d) for d in TIER_1_DOMAINS):
            return 1
        if host in TIER_2_DOMAINS or any(host.endswith("." + d) for d in TIER_2_DOMAINS):
            return 2
        return 3
    except Exception:
        return 3

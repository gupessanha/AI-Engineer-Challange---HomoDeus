"""Pydantic schemas for tool I/O.

Every tool returns a typed object with a `status` discriminator so the agent
can branch on technical failure (`infra_error`) vs domain emptiness (`empty`)
vs success (`ok`). This is decision D4 from the design doc.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SearchResult(BaseModel):
    url: str
    title: str
    snippet: str
    tier: Literal[1, 2, 3]


class SearchResponse(BaseModel):
    status: Literal["ok", "empty", "infra_error", "rate_limited"]
    results: list[SearchResult] = Field(default_factory=list)
    error_message: str | None = None
    retry_after: int | None = None


class FetchResponse(BaseModel):
    status: Literal["ok", "infra_error", "not_found", "paywall"]
    url: str
    title: str | None = None
    content: str | None = None
    tier: Literal[1, 2, 3] | None = None
    error_message: str | None = None


class LookupResult(BaseModel):
    article_number: str
    article_title: str
    text: str
    cite_url: str
    score: float


class LookupResponse(BaseModel):
    status: Literal["ok", "empty", "infra_error"]
    results: list[LookupResult] = Field(default_factory=list)
    error_message: str | None = None

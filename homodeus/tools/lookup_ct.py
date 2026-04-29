"""BM25 lookup over the local Código do Trabalho index.

The index is built once offline by `scripts/build_ct_index.py` and
serialized to `data/`. This module loads it lazily on first call and
keeps it in module-level globals for subsequent queries.
"""
from __future__ import annotations

import json
import pickle
from pathlib import Path

from rank_bm25 import BM25Okapi

from .. import config
from .schemas import LookupResponse, LookupResult

ARTICLES_PATH = config.DATA_DIR / "codigo_trabalho_articles.json"
INDEX_PATH = config.DATA_DIR / "ct_bm25_index.pkl"

MIN_SCORE = 1.0
DEFAULT_TOP_K = 5

_articles: list[dict] | None = None
_index: BM25Okapi | None = None


def _load() -> None:
    """Load the JSON corpus and pickled BM25 index into module globals."""
    global _articles, _index
    if _articles is not None and _index is not None:
        return
    if not ARTICLES_PATH.exists() or not INDEX_PATH.exists():
        raise RuntimeError(
            "Índice do CT não encontrado. Corre "
            "`python scripts/build_ct_index.py` primeiro."
        )
    with ARTICLES_PATH.open(encoding="utf-8") as f:
        _articles = json.load(f)
    with INDEX_PATH.open("rb") as f:
        _index = pickle.load(f)


def lookup_codigo_trabalho(
    query: str, top_k: int = DEFAULT_TOP_K
) -> LookupResponse:
    """BM25 lookup. Returns up to `top_k` articles above `MIN_SCORE`."""
    try:
        _load()
        assert _articles is not None and _index is not None

        tokens = query.lower().split() if query else []
        if not tokens:
            return LookupResponse(status="empty")

        scores = _index.get_scores(tokens)
        if len(scores) == 0 or float(max(scores)) < MIN_SCORE:
            return LookupResponse(status="empty")

        ordered = sorted(range(len(scores)), key=lambda i: -scores[i])
        results: list[LookupResult] = []
        for i in ordered:
            if scores[i] < MIN_SCORE:
                break
            a = _articles[i]
            results.append(
                LookupResult(
                    article_number=a["article_number"],
                    article_title=a["article_title"],
                    text=a["text"],
                    cite_url=a["cite_url"],
                    score=float(scores[i]),
                )
            )
            if len(results) >= top_k:
                break

        if not results:
            return LookupResponse(status="empty")
        return LookupResponse(status="ok", results=results)

    except RuntimeError as e:
        return LookupResponse(status="infra_error", error_message=str(e))
    except Exception as e:
        return LookupResponse(status="infra_error", error_message=f"{type(e).__name__}: {e}")

"""Build the BM25 index for the Código do Trabalho.

Two URLs in play:
    - CORPUS_URL  → where we download the article *text* from. We use the
      PGDL Lisboa "print" view because the canonical DRE consolidated page
      is a JavaScript-rendered OutSystems SPA that returns ~2 KB of bootstrap
      HTML to plain `requests`. PGDL (T3) gives us 600+ articles in clean,
      parseable static HTML.
    - CITE_URL    → what we put inside `cite_url` for every result. Always
      DRE (T1), per design decision D3. The user is told to consult the
      official DRE consolidated page; PGDL is an internal corpus detail.

Usage:
    python scripts/build_ct_index.py

Output:
    data/codigo_trabalho_articles.json
    data/ct_bm25_index.pkl

Strategy:
    1. Download the PGDL "print" HTML of Lei 7/2009 (Código do Trabalho).
    2. Parse articles with a regex that captures
       `Artigo N.º\\nTítulo\\n<corpo>` blocks.
    3. If we end up with < MIN_ARTICLES, fall back to fixed-size chunks
       (1500 chars, 200 overlap) so that the index is still useful even
       if the DOM shape changes.
    4. Build a BM25Okapi over the concatenated title+text of each unit.
    5. Run a smoke query to validate the index.
"""
from __future__ import annotations

import json
import pickle
import re
import sys
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from rank_bm25 import BM25Okapi

CORPUS_URL = (
    "https://www.pgdlisboa.pt/leis/lei_print_articulado.php"
    "?tabela=leis&artigo_id=&nid=1047&nversao=&tabela=leis"
)
CITE_URL = "https://diariodarepublica.pt/dr/legislacao-consolidada/lei/2009-34546475"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"

ARTICLE_RE = re.compile(
    r"Artigo\s+(\d+\.?º?[\-A-Z]*)\s*\n([^\n]+)\n(.+?)(?=Artigo\s+\d+\.?º|\Z)",
    re.DOTALL,
)

CHUNK_SIZE = 1500
CHUNK_OVERLAP = 200
MIN_ARTICLES = 100
MAX_ARTICLE_TEXT = 3000


def fetch_ct_html() -> str:
    resp = requests.get(
        CORPUS_URL, timeout=30, headers={"User-Agent": "Mozilla/5.0 (HomoDeus Agent)"}
    )
    resp.raise_for_status()
    return resp.text


def _slugify_article_number(num: str) -> str:
    return num.replace(".", "-").replace("º", "").strip("-")


def parse_articles(html: str) -> list[dict]:
    """Extract `Artigo N.º` blocks. Returns [] on regex miss."""
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text("\n", strip=True)

    articles: list[dict] = []
    for match in ARTICLE_RE.finditer(text):
        num = match.group(1).strip()
        title = match.group(2).strip()
        body = match.group(3).strip()
        if len(body) < 30:
            continue
        articles.append(
            {
                "article_number": num,
                "article_title": title,
                "text": body[:MAX_ARTICLE_TEXT],
                "cite_url": f"{CITE_URL}/artigo-{_slugify_article_number(num)}",
            }
        )
    return articles


def fallback_fixed_chunks(html: str) -> list[dict]:
    """Last-resort fallback: ignore article structure, slice plain text."""
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text("\n", strip=True)

    chunks: list[dict] = []
    step = max(1, CHUNK_SIZE - CHUNK_OVERLAP)
    for i, start in enumerate(range(0, len(text), step), start=1):
        body = text[start : start + CHUNK_SIZE].strip()
        if len(body) < 200:
            continue
        chunks.append(
            {
                "article_number": f"chunk-{i:04d}",
                "article_title": f"Excerto {i}",
                "text": body,
                "cite_url": CITE_URL,
            }
        )
    return chunks


def build_index(articles: list[dict]) -> BM25Okapi:
    corpus = [
        f"{a['article_title']} {a['text']}".lower().split() for a in articles
    ]
    return BM25Okapi(corpus)


def main() -> int:
    DATA_DIR.mkdir(exist_ok=True)
    print(f"A descarregar corpus de {CORPUS_URL}...")
    print(f"(citações apontarão para {CITE_URL})")
    html = fetch_ct_html()
    print(f"HTML: {len(html)} chars")

    print("A parsear artigos...")
    articles = parse_articles(html)
    print(f"Artigos extraídos: {len(articles)}")

    if len(articles) < MIN_ARTICLES:
        print(
            f"⚠️  Menos de {MIN_ARTICLES} artigos — a usar fallback de chunks fixos.",
            file=sys.stderr,
        )
        for a in articles[:5]:
            print(f"  preview: {a['article_number']} — {a['article_title']}")
        articles = fallback_fixed_chunks(html)
        print(f"Chunks: {len(articles)}")
        if not articles:
            print("✗ Falha total: nenhum chunk extraído.", file=sys.stderr)
            return 1

    print("A construir índice BM25...")
    index = build_index(articles)

    articles_path = DATA_DIR / "codigo_trabalho_articles.json"
    index_path = DATA_DIR / "ct_bm25_index.pkl"
    with articles_path.open("w", encoding="utf-8") as f:
        json.dump(articles, f, ensure_ascii=False, indent=2)
    with index_path.open("wb") as f:
        pickle.dump(index, f)

    print(f"✓ {articles_path} ({articles_path.stat().st_size // 1024} KB)")
    print(f"✓ {index_path} ({index_path.stat().st_size // 1024} KB)")
    print(f"✓ Unidades indexadas: {len(articles)}")

    query = "férias anuais"
    scores = index.get_scores(query.lower().split())
    top_3 = sorted(enumerate(scores), key=lambda x: -x[1])[:3]
    print(f"\nSmoke query: '{query}'")
    for idx, score in top_3:
        a = articles[idx]
        print(f"  {a['article_number']} ({a['article_title']}) — score {score:.2f}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

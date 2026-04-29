"""Gemini FunctionDeclaration objects exposed to the agent.

Names and parameter shapes must match exactly what the runner dispatches
in `_execute_tool`. Descriptions are routing hints — they tell Gemini
*when* to pick each tool. The CT-vs-search routing (D-extra) is encoded
here in the descriptions plus the system prompt.
"""
from __future__ import annotations

from google.genai import types

LOOKUP_CT_DECL = types.FunctionDeclaration(
    name="lookup_codigo_trabalho",
    description=(
        "Busca BM25 no índice local do Código do Trabalho. "
        "USA SEMPRE PRIMEIRO para perguntas sobre: férias, subsídios, despedimento, "
        "aviso prévio, contratos (sem termo, a termo, comissão), justa causa, lay-off, "
        "parentalidade, cláusula de não-concorrência. "
        "Devolve artigos com texto integral e URL canónico DRE para citação."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "query": types.Schema(
                type=types.Type.STRING,
                description="Termos de pesquisa em PT-PT, formato natural.",
            ),
            "top_k": types.Schema(
                type=types.Type.INTEGER,
                description="Número de artigos a retornar (default 5).",
            ),
        },
        required=["query"],
    ),
)

SEARCH_DECL = types.FunctionDeclaration(
    name="search_official_sources",
    description=(
        "Pesquisa em fontes oficiais portuguesas (DRE, ACT, Finanças, CITE, "
        "Seg-Social, jurisprudência). Use para: TSU, IRS, salário mínimo, IAS, "
        "jurisprudência, CITE, regimes especiais — fora do CT. "
        "Status pode ser 'ok' (resultados), 'empty' (vazio), 'infra_error' "
        "(falha técnica), 'rate_limited'."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "query": types.Schema(
                type=types.Type.STRING, description="Termos em PT-PT."
            ),
        },
        required=["query"],
    ),
)

FETCH_DECL = types.FunctionDeclaration(
    name="fetch_url",
    description=(
        "Obtém conteúdo completo de URL específico, vindo de search_official_sources. "
        "Use quando o snippet não basta."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "url": types.Schema(
                type=types.Type.STRING,
                description="URL completo retornado por search_official_sources.",
            ),
        },
        required=["url"],
    ),
)

DATE_DECL = types.FunctionDeclaration(
    name="get_current_date",
    description=(
        "Devolve a data atual no formato YYYY-MM-DD. "
        "Use sempre que a pergunta envolva valor periódico (salário mínimo, IAS, "
        "escalões IRS) antes de decidir qual portaria/despacho citar."
    ),
    parameters=types.Schema(type=types.Type.OBJECT, properties={}),
)

ALL_TOOLS = [
    types.Tool(
        function_declarations=[
            LOOKUP_CT_DECL,
            SEARCH_DECL,
            FETCH_DECL,
            DATE_DECL,
        ]
    )
]

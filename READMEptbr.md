# HomoDeus Agent

> 🌐 [PT-PT](./READMEptpt.md) · [English](./README.md) · **PT-BR**

Agente conversacional para **direito do trabalho português** e **processamento salarial**, construído em um desafio técnico de <48h.

**Stack:** Python 3.11+ • Google Gemini 2.5 Pro (agente) + Flash (juiz da eval) via `google-genai` • Tavily com tier filtering • Índice BM25 local do Código do Trabalho • Pydantic v2 • Rich CLI.

---

## Quickstart

```bash
git clone <repo>
cd homodeus
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env       # preencha GEMINI_API_KEY e TAVILY_API_KEY
python scripts/build_ct_index.py   # constrói data/ct_bm25_index.pkl (uma vez)
python -m homodeus.cli      # inicia o REPL
```

`.env` mínimo:

```
GEMINI_API_KEY=...
TAVILY_API_KEY=...
# Opcionais:
GROQ_API_KEY=...                    # fallback se Gemini der quota sustained
LLM_PROVIDER=gemini                 # ou "groq" para bypassar Gemini
GEMINI_MODEL_PRIMARY=gemini-2.5-pro # default; use flash para baixar custo
```

---

## Arquitetura

```
                          User
                           │
                           ▼
                ┌────────────────────┐
                │  homodeus.cli      │
                │  rich REPL         │
                └─────────┬──────────┘
                          │
                          ▼
          ┌───────────────────────────────┐
          │  HomoDeusAgent (runner.py)    │
          │  Gemini 2.5 Pro · sha256[:12] │
          │  budget=10 · loop detection   │
          └─┬──────┬──────────┬──────┬────┘
            │      │          │      │
   ROUTING DECIDIDO PELO LLM via FunctionDeclarations
            │      │          │      │
            ▼      ▼          ▼      ▼
   ┌─────────────┐ ┌────────────────┐ ┌──────────┐ ┌───────────┐
   │ lookup_     │ │ search_        │ │ fetch_   │ │ get_      │
   │ codigo_     │ │ official_      │ │ url      │ │ current_  │
   │ trabalho    │ │ sources        │ │          │ │ date      │
   └──────┬──────┘ └────────┬───────┘ └────┬─────┘ └───────────┘
          │                 │              │
          ▼                 ▼              ▼
   ┌────────────┐    ┌──────────────┐   ┌─────────────────────┐
   │ BM25 LOCAL │    │ Tavily com   │   │ requests +          │
   │ 615 art.   │    │ include_     │   │ trafilatura (HTML)  │
   │ data/*.pkl │    │ domains=T1∪T2│   │ ou pypdf (PDF)      │
   └────────────┘    └──────────────┘   └─────────────────────┘
       Corpus: PGDL    DRE, ACT, CITE,         Same domains;
       Cite : DRE      Finanças, Seg-Soc,      tier classified
                       DGSI, IEFP, TC

       ╰── ESTRATÉGIA HÍBRIDA: CT estável → BM25; resto → web search ──╯
```

**Componentes:**

- **`HomoDeusAgent`** — multi-turno com Gemini function calling. Cada turno: budget de 10 tool calls, hash-based loop detection sobre `(query, top-3 URLs)`, sha256[:12] do system prompt para rastreabilidade da eval.
- **Tools:** 4 `FunctionDeclaration` expostas ao Gemini. Cada tool retorna um `BaseModel` Pydantic com discriminator `status`.
- **Retrieval híbrida:** o **CT** (615 artigos da Lei 7/2009 consolidada — legislação portuguesa, distinta da CLT brasileira) é indexado offline em BM25 e consultado em <50ms. **IRS, TSU, salário mínimo, IAS, jurisprudência, CITE** são pesquisados online via Tavily com `include_domains` restrito aos tiers 1 e 2 portugueses oficiais. O agente decide qual usar com base nas descrições das tools + instruções no system prompt.
- **Tier system:** cada URL é classificado T1/T2/T3 pelo módulo `tools/tiers.py`. T3 nunca é citado (mas pode ser usado internamente para search expansion).
- **Provider switch:** `LLM_PROVIDER=groq` desvia chamadas para `groq_adapter` (tradutor google-genai ↔ OpenAI tools), permitindo rodar contra Llama 3.3 70B via Groq quando o Gemini está em quota sustained.

---

## Decisões de design

Documentadas em [DESIGN_DECISIONSptbr.md](./DESIGN_DECISIONSptbr.md). D1–D11 vieram de uma sessão de **stress-testing (grilling)** onde o assistente foi confrontado com edge cases e perguntas adversárias até cada regra ficar estável. D-extra (retrieval híbrido) e Judge Model foram fechadas durante a implementação, ao colidir com limites práticos do Gemini free tier e do Flash sobre valores periódicos.

---

## Como rodar a eval

```bash
# Eval contra v2 (e contra v1 para baseline)
python -m eval.runner system_prompt_v2.txt eval/cases.json
python -m eval.runner system_prompt_v1.txt eval/cases.json

# Comparativo markdown
python -m eval.report \
    results/eval_<v1_hash>_<ts>.json \
    results/eval_<v2_hash>_<ts>.json \
    results/REPORT.md
```

A eval roda 12 casos em sequência com `INTER_CASE_DELAY_S=7` para respeitar o rate limit do tier; cada caso tem até 4 tentativas (backoff 20s) sobre erros transitórios do Gemini (5xx). Outputs em `results/eval_<sha256[:12]>_<YYYYMMDD_HHMMSS>.json` com métricas determinísticas + julgamento LLM por caso.

---

## Resultados

Comparativo completo em [results/REPORTptbr.md](./results/REPORTptbr.md), com decomposição em 3 runs para isolar dois efeitos ortogonais (prompt vs modelo):

|                                 | v1-Flash | v2-Flash | v2-Pro   |
| ------------------------------- | -------- | -------- | -------- |
| factual correctness (LLM-judge) | 75%      | 75%      | **83%**  |
| behavior_match                  | 67%      | 83%      | **92%**  |
| citation_present                | 75%      | 92%      | **100%** |
| citation_tier_ok                | 83%      | 100%     | 100%     |
| must_not_contain                | 92%      | 100%     | 100%     |
| year_reference                  | 92%      | 100%     | 100%     |
| tool_usage                      | 92%      | 100%     | 92%      |

**Efeito do prompt (v1-Flash → v2-Flash):** factual correctness empata em 75%, mas todas as métricas comportamentais sobem +8 a +17 pp. v2 produz um agente mais disciplinado em citação, tier filtering e refusal handling sem alterar o número de respostas factualmente corretas.

**Efeito do modelo (v2-Flash → v2-Pro):** factual correctness sobe **+8 pp**. O caso pivot é Q1 — Flash escolhia o PDF de "subsídio reestruturação familiar" como fonte primária para o salário mínimo; Pro seleciona corretamente a portaria DRE. Pequena variância em ground_truth e tool_usage (−8 pp cada) atribuível a wording da resposta entre runs (n=12 é pequeno).

**Efeito combinado (v1-Flash → v2-Pro):** ~+17 pp de prompt + ~+8 pp de modelo nas métricas comportamentais. Sem regressão em nenhuma métrica.

Falhas que persistem em v2-Pro:

- **Q5** (ambiguous_4F) — agente responde diretamente sem pedir esclarecimento. Falha do agente em acionar D11.A.
- **Q7** (IRS 2026) — Tavily não retorna fonte estável para tabelas IRS 2026; v2-Pro identifica honestamente a limitação ("usa tabelas 2024") em vez de alucinar — comportamento melhor que Flash, mas continua a falhar a métrica.

---

## Estrutura do projeto

```
homodeus/
├── README.md                         # English (canônico)
├── READMEptpt.md / READMEptbr.md     # PT-PT, PT-BR
├── DESIGN_DECISIONS.md               # English (canônico)
├── DESIGN_DECISIONSptpt.md / DESIGN_DECISIONSptbr.md
├── system_prompt_v1.txt              # baseline simples (~12 KB)
├── system_prompt_v2.txt              # v2 com decisões D1-D11 (~25 KB)
├── requirements.txt
├── .env.example
├── data/
│   ├── codigo_trabalho_articles.json # 615 artigos (gerados offline)
│   └── ct_bm25_index.pkl             # índice BM25 serializado
├── homodeus/
│   ├── config.py                     # .env + constantes
│   ├── tools/
│   │   ├── schemas.py                # Pydantic discriminators
│   │   ├── tiers.py                  # classify_tier()
│   │   ├── search.py                 # Tavily + tier filtering
│   │   ├── fetch.py                  # HTML/PDF extraction
│   │   ├── date.py                   # get_current_date()
│   │   └── lookup_ct.py              # BM25 local
│   ├── agent/
│   │   ├── llm_client.py             # call_llm() dispatch (Gemini ↔ Groq)
│   │   ├── groq_adapter.py           # google-genai ↔ OpenAI tools translator
│   │   ├── runner.py                 # HomoDeusAgent loop
│   │   ├── budget.py                 # TurnBudget (D5)
│   │   ├── loop_detection.py         # hash-based (D5)
│   │   └── tool_definitions.py       # FunctionDeclarations
│   └── cli.py                        # rich REPL
├── eval/
│   ├── cases.json                    # 12 casos (Q1-Q12)
│   ├── metrics.py                    # 8 métricas determinísticas
│   ├── judge.py                      # LLM-as-judge calibrado
│   ├── runner.py                     # eval com retry + backoff
│   └── report.py                     # comparativo v1 ↔ v2
├── scripts/
│   └── build_ct_index.py             # one-off: extrai CT, indexa BM25
├── results/
│   ├── REPORT.md                     # output da eval comparativa (English, canônico)
│   ├── REPORTptpt.md / REPORTptbr.md # PT-PT, PT-BR
│   └── eval_v{1,2}_{flash,pro}_final.json # snapshots congelados para auditoria
└── tests/
    ├── test_tools.py                 # 26 testes (tiers, schemas, date)
    └── test_agent.py                 # 21 testes (budget, loop, mocked agent)
```

---

## Limitações conhecidas e o que mudaria com mais uma semana

A seção **Roadmap com +1 semana** em [DESIGN_DECISIONSptbr.md](./DESIGN_DECISIONSptbr.md#roadmap-com-1-semana-1-pessoa-sem-cronograma) tem o detalhe completo (falhas observadas + dívida técnica + eval + operações + o que ficaria igual). Em resumo:

- **Falhas da eval com fix conhecido:** Q5 (triggers de esclarecimento 4F mais imperativos + regex mais permissivo na métrica), Q7 (substituir `pypdf` por `pdfplumber` para tabelas, ou pré-indexar valores periódicos em uma tabela dedicada), Q1 sob Flash (re-ranking de search results por tier × relevância de title).
- **Dívida técnica explícita:** stemming PT no BM25 (`PortugueseStemmer`), fallback reativo Gemini→Groq (adapter já existe, falta circuit breaker), penalty T3 graduada em vez de binária, parsing CT mais robusto via `playwright` headless contra a DRE.
- **Eval com mais resolução:** alargar de n=12 para 50–80 casos com ≥20% multi-turno (exercita D6, hoje sem cobertura), multi-run averaging 3–5× por caso, **cross-model judge** (Llama via Groq) para mitigar auto-bias do Gemini-julga-Gemini, suite adversarial expandida, caching layer sobre Tavily para estabilizar variância.
- **Operações:** CI (pytest on push), dependency pinning exato, telemetria de tokens/custo/latência por caso.
- **O que ficaria igual** com mais tempo e orçamento: D3 tier system, granularidade de 4 tools, bandas B1/B2/B3, hash do prompt, status discriminator, juiz em Flash. Decisões por mérito, não por restrição.

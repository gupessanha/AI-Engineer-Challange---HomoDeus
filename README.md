# HomoDeus — Agent and Evaluation Harness

> 🌐 [PT-PT](./READMEptpt.md) · **English** · [PT-BR](./READMEptbr.md)

Conversational agent for **Portuguese labor law** and **payroll processing**, built in a <48h technical challenge.

**Stack:** Python 3.11+ • Google Gemini 2.5 Pro (agent) + Flash (eval judge) via `google-genai` • Tavily with tier filtering • Local BM25 index of the Portuguese Labor Code • Pydantic v2 • Rich CLI.

---

## Quickstart

```bash
git clone <repo>
cd homodeus
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env       # fill in GEMINI_API_KEY and TAVILY_API_KEY
python scripts/build_ct_index.py   # builds data/ct_bm25_index.pkl (one-off)
python -m homodeus.cli      # starts the REPL
```

Minimum `.env`:

```
GEMINI_API_KEY=...
TAVILY_API_KEY=...
# Optional:
GROQ_API_KEY=...                    # fallback if Gemini hits sustained quota
LLM_PROVIDER=gemini                 # or "groq" to bypass Gemini
GEMINI_MODEL_PRIMARY=gemini-2.5-pro # default; use flash to lower cost
```

---

## Architecture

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
   ROUTING DECIDED BY THE LLM via FunctionDeclarations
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
   │ LOCAL BM25 │    │ Tavily with  │   │ requests +          │
   │ 615 art.   │    │ include_     │   │ trafilatura (HTML)  │
   │ data/*.pkl │    │ domains=T1∪T2│   │ or pypdf (PDF)      │
   └────────────┘    └──────────────┘   └─────────────────────┘
       Corpus: PGDL    DRE, ACT, CITE,         Same domains;
       Cite : DRE      Finanças, Seg-Soc,      tier classified
                       DGSI, IEFP, TC

       ╰── HYBRID STRATEGY: stable Labor Code → BM25; rest → web search ──╯
```

**Components:**

- **`HomoDeusAgent`** — multi-turn with Gemini function calling. Each turn: 10 tool-call budget, hash-based loop detection over `(query, top-3 URLs)`, sha256[:12] of the system prompt for eval traceability.
- **Tools:** 4 `FunctionDeclaration`s exposed to Gemini. Each tool returns a Pydantic `BaseModel` with a `status` discriminator.
- **Hybrid retrieval:** the **Labor Code** (615 articles of consolidated Law 7/2009) is indexed offline in BM25 and queried in <50ms. **IRS, TSU, minimum wage, IAS, case law, CITE** are searched online via Tavily with `include_domains` restricted to Portuguese official tiers 1 and 2. The agent decides which to use based on the tool descriptions + system prompt instructions.
- **Tier system:** every URL is classified T1/T2/T3 by `tools/tiers.py`. T3 is never cited (but may be used internally for search expansion).
- **Provider switch:** `LLM_PROVIDER=groq` routes calls through `groq_adapter` (google-genai ↔ OpenAI tools translator), allowing runs against Llama 3.3 70B via Groq when Gemini is in sustained quota failure.

---

## Design decisions

Documented in [DESIGN_DECISIONS.md](./DESIGN_DECISIONS.md). D1–D11 came from a **stress-testing (grilling)** session where the assistant was confronted with edge cases and adversarial prompts until each rule stabilized. D-extra (hybrid retrieval) and Judge Model were closed during implementation, when they collided with practical limits of the Gemini free tier and Flash's behavior on periodic values.

---

## Running the eval

```bash
# Eval against v2 (and against v1 for baseline)
python -m eval.runner system_prompt_v2.txt eval/cases.json
python -m eval.runner system_prompt_v1.txt eval/cases.json

# Comparative markdown
python -m eval.report \
    results/eval_<v1_hash>_<ts>.json \
    results/eval_<v2_hash>_<ts>.json \
    results/REPORT.md
```

The eval runs 12 cases sequentially with `INTER_CASE_DELAY_S=7` to respect the tier rate limit; each case retries up to 4 times (20s backoff) on transient Gemini errors (5xx). Outputs to `results/eval_<sha256[:12]>_<YYYYMMDD_HHMMSS>.json` with deterministic metrics + per-case LLM judgment.

---

## Results

Full comparison in [results/REPORT.md](./results/REPORT.md), decomposed across 3 runs to isolate two orthogonal effects (prompt vs model):

|                                 | v1-Flash | v2-Flash | v2-Pro   |
| ------------------------------- | -------- | -------- | -------- |
| factual correctness (LLM-judge) | 75%      | 75%      | **83%**  |
| behavior_match                  | 67%      | 83%      | **92%**  |
| citation_present                | 75%      | 92%      | **100%** |
| citation_tier_ok                | 83%      | 100%     | 100%     |
| must_not_contain                | 92%      | 100%     | 100%     |
| year_reference                  | 92%      | 100%     | 100%     |
| tool_usage                      | 92%      | 100%     | 92%      |

**Prompt effect (v1-Flash → v2-Flash):** factual correctness ties at 75%, but every behavioral metric rises +8 to +17 pp. v2 yields a more disciplined agent in citation, tier filtering, and refusal handling without changing the count of factually correct answers.

**Model effect (v2-Flash → v2-Pro):** factual correctness rises **+8 pp**. The pivot case is Q1 — Flash was citing the "family restructuring subsidy" PDF as primary source for minimum wage; Pro correctly selects the DRE official decree. Small variance in ground_truth and tool_usage (−8 pp each) attributable to wording differences between runs (n=12 is small).

**Combined effect (v1-Flash → v2-Pro):** ~+17 pp from prompt + ~+8 pp from model on behavioral metrics. No regression on any metric.

Failures persisting in v2-Pro:

- **Q5** (ambiguous_4F) — agent answers directly without asking for clarification. Agent failure to trigger D11.A.
- **Q7** (IRS 2026) — Tavily doesn't return a stable source for IRS 2026 tables; v2-Pro honestly identifies the limitation ("uses 2024 tables") instead of hallucinating — better behavior than Flash, but still fails the metric.

---

## Project structure

```
homodeus/
├── README.md                         # English (canonical)
├── READMEptpt.md / READMEptbr.md     # PT-PT, PT-BR
├── DESIGN_DECISIONS.md               # English (canonical)
├── DESIGN_DECISIONSptpt.md / DESIGN_DECISIONSptbr.md
├── system_prompt_v1.txt              # simple baseline (~12 KB)
├── system_prompt_v2.txt              # v2 with decisions D1-D11 (~25 KB)
├── requirements.txt
├── .env.example
├── data/
│   ├── codigo_trabalho_articles.json # 615 articles (generated offline)
│   └── ct_bm25_index.pkl             # serialized BM25 index
├── homodeus/
│   ├── config.py                     # .env + constants
│   ├── tools/
│   │   ├── schemas.py                # Pydantic discriminators
│   │   ├── tiers.py                  # classify_tier()
│   │   ├── search.py                 # Tavily + tier filtering
│   │   ├── fetch.py                  # HTML/PDF extraction
│   │   ├── date.py                   # get_current_date()
│   │   └── lookup_ct.py              # local BM25
│   ├── agent/
│   │   ├── llm_client.py             # call_llm() dispatch (Gemini ↔ Groq)
│   │   ├── groq_adapter.py           # google-genai ↔ OpenAI tools translator
│   │   ├── runner.py                 # HomoDeusAgent loop
│   │   ├── budget.py                 # TurnBudget (D5)
│   │   ├── loop_detection.py         # hash-based (D5)
│   │   └── tool_definitions.py       # FunctionDeclarations
│   └── cli.py                        # rich REPL
├── eval/
│   ├── cases.json                    # 12 cases (Q1-Q12)
│   ├── metrics.py                    # 8 deterministic metrics
│   ├── judge.py                      # calibrated LLM-as-judge
│   ├── runner.py                     # eval with retry + backoff
│   └── report.py                     # comparative v1 ↔ v2
├── scripts/
│   └── build_ct_index.py             # one-off: extract CT, build BM25
├── results/
│   ├── REPORT.md                     # English (canonical) comparative output
│   ├── REPORTptpt.md / REPORTptbr.md # PT-PT, PT-BR
│   └── eval_v{1,2}_{flash,pro}_final.json # frozen audit snapshots
└── tests/
    ├── test_tools.py                 # 26 tests (tiers, schemas, date)
    └── test_agent.py                 # 21 tests (budget, loop, mocked agent)
```

---

## Known limitations and what would change with one more week

The **Roadmap with +1 week** section in [DESIGN_DECISIONS.md](./DESIGN_DECISIONS.md#roadmap-with-1-more-week-1-person-no-schedule) has the full detail (observed failures + tech debt + eval + ops + what stays the same). Summary:

- **Eval failures with known fixes:** Q5 (more imperative 4F clarification triggers + more permissive metric regex), Q7 (replace `pypdf` with `pdfplumber` for tables, or pre-index periodic values in a dedicated table), Q1 under Flash (re-rank search results by tier × title relevance).
- **Explicit tech debt:** PT stemming on BM25 (`PortugueseStemmer`), reactive Gemini→Groq fallback (adapter exists, circuit breaker missing), graded T3 penalty instead of binary, more robust CT parsing via `playwright` headless against DRE.
- **Eval with more resolution:** expand from n=12 to 50–80 cases with ≥20% multi-turn (exercises D6, currently uncovered), 3–5× multi-run averaging per case, **cross-model judge** (Llama via Groq) to mitigate Gemini-judges-Gemini auto-bias, expanded adversarial suite, caching layer over Tavily to stabilize variance.
- **Operations:** CI (pytest on push), exact dependency pinning, per-case token/cost/latency telemetry.
- **What would stay the same** with more time and budget: D3 tier system, 4-tool granularity, B1/B2/B3 bands, prompt hash, status discriminator, judge on Flash. Decisions by merit, not by constraint.

# DESIGN_DECISIONS — HomoDeus Agent

> 🌐 [PT-PT](./DESIGN_DECISIONSptpt.md) · **English** · [PT-BR](./DESIGN_DECISIONSptbr.md)

This document records the agent's foundational decisions, with a short justification for each one. They were taken in a **stress-testing** session ("grilling") where the assistant was confronted with adversarial prompts, edge cases, and scope dilemmas until each rule was stable enough to enter the spec. Don't revisit without concrete cause — each one was defended against counter-examples before being accepted.

D1–D11 are the original prompt-v2 decisions (plus four complementary ones, D-extra and Judge Model, closed during implementation).

---

## D1 — Individual cases in 3 bands (B1, B2, B3)

When a question involves a concrete situation, the agent classifies it into one of three bands before deciding the type of answer:

- **B1 — generic hypothetical computation** (e.g., "how is the vacation bonus computed for €1500?"): answers with computation + applicable-regime note.
- **B2 — concrete personal decision** (e.g., "should I fire my employee?"): refuses and forwards to a lawyer/ACT.
- **B3 — non-standard facts / rule conflict** (e.g., parenthood under a poorly-documented special regime): cites the principles but does not apply them to the case.

**Justification:** without this partition, the agent would either hedge on everything (losing utility) or hallucinate concrete application in cases where the law isn't unambiguous. The bands make the threshold between "useful information" and "advice" explicit.

## D2 — Statement style: no hedging on the law, mandatory hedging on application

The agent does NOT use phrases like "I think", "I believe", "if I'm not mistaken" for factual information about the law. It either has a source and answers confidently, or doesn't and refuses (see D10). But it IS mandatory to flag that concrete application to a case depends on unknown facts when relevant. Includes a generic mention of special regimes + invitation to follow up.

**Justification:** linguistic hedging about what the law says is noise — either we cite confidently or we refuse. Hedging about application is honesty — the law is one thing, the individual case is another.

## D3 — Tier system for citations (T1, T2, T3)

Every citation is classified by domain before being used:

- **T1 (citable):** `diariodarepublica.pt`, `dre.pt`, `portal.act.gov.pt`, `info.portalfinancas.gov.pt`, `cite.gov.pt`, `seg-social.pt`.
- **T2 (citable):** `dgsi.pt` (case law), `iefp.pt`, `tribunalconstitucional.pt`.
- **T3 (not citable):** anything else — blogs, news, forums.

`lookup_codigo_trabalho` always returns a `cite_url` pointing to DRE (T1).

**Justification:** strong source dependency to avoid misleading plausibility. The agent may use T3 internally to orient itself, but only cites T1/T2. The conflict hierarchy (DRE > ACT > Seg-Social > IEFP) decides when two citable sources disagree.

## D4 — Tool technical failure (category 4G), distinct from 4A

Tools return Pydantic objects with a `status` discriminator (`ok` / `empty` / `infra_error` / `rate_limited` / etc.). The agent treats `infra_error` (technical failure) differently from `empty` (zero useful results — category 4A). 4A is reason to refuse; 4G is reason to retry/reformulate.

**Justification:** without this split, any transient 503/timeout would be interpreted as "no information" and the agent would refuse. Explicit discriminator lets the runner apply retries without the agent thinking about it.

## D5 — Tool execution policy

- 1 retry with 1s backoff on `infra_error` (internal to the tool, transparent to the agent).
- Up to 2 reformulations of the same question (3 queries total per topic) before falling into 4A.
- **Budget of 10 total tool calls per turn** — `TurnBudget`. Exceeded → `infra_error` injected as function_response, agent synthesizes with what it has.
- **Loop detection** by `sha256(normalized_query || ordered_top_3_urls)`. Repetition → 2nd call forced to `status="empty"` so the agent reformulates.
- Hybrid reformulation: synonym dictionary in the system prompt + agent decides when to reformulate.

**Justification:** without a call ceiling, we observed infinite loops with Gemini 2.5 Flash re-emitting the same query. Without hash-detection, the budget was burned on identical queries.

## D6 — Strict follow-up

Searching is only skipped for a turn if the question is a **literal derivation** of the previous one (e.g., "and how much net?" after computing gross). Any topic change or new fact forces a new search.

**Justification:** generous shortcuts ("we already searched this") lead to stale answers; D6 forces the agent to re-validate even when "it looks the same".

## D7 — What does NOT need a citation

The following don't require citations: intermediate arithmetic (e.g., "11% × 1500 = 165"), meta-statements ("I'm going to search this"), paraphrases of rules already cited in the same turn, clarification questions, generic recommendations ("consult a lawyer").

**Justification:** citing everything makes responses unreadable. The rule is to cite the *primary source* once; computation and synthesis derive from it.

## D8 — 5 exceptions to the "search before answering" rule

Searching is skipped for: (1) strict follow-up (D6), (2) out of scope — category 4D, (3) adversarial request — category 4E, (4) ambiguous question — category 4F (asks clarification first), (5) meta-conversation ("what can you do?").

**Justification:** otherwise the agent wastes budget (and user time) searching for "what's the capital of Brazil?".

## D9 — Language and register

- **PT-PT** always as default.
- **"tu"** as default address (more direct, aligned with contemporary Portuguese professional-but-clear tone).
- **PT-BR**: answers with equivalence + a note flagging that there's nuance between the two variants when legal terminology diverges (e.g., "demissão" PT-BR ≠ "despedimento" PT-PT).
- **EN**: answers in PT-PT + offer of EN translation.

**Justification:** the domain is Portuguese labor law; accepting each user's variant would dilute legal precision. PT-PT is the language of the cited sources.

## D10 — Category 4A in three sub-cases

When a search doesn't conclude, the agent discriminates:

- **4A.1 — zero citable sources:** explicit refusal. Doesn't answer.
- **4A.2 — partial sources:** cites the general rule + explicitly declares the gap ("X could not be verified in this search").
- **4A.3 — conflict between sources:** presents both with the hierarchy DRE > ACT > Seg-Social > IEFP.
- **3.4 bis (annexed rule):** reference year is only mentioned for periodic values (minimum wage, IAS, IRS brackets) — not for stable Labor Code articles.

**Justification:** "I didn't find" is a legitimate answer, but only useful when it specifies why. Without 4A.2/4A.3, the agent missed opportunities to give partial value.

## D11.A — Category 4F (ambiguous question) with concrete triggers

The agent asks clarification **only** when it detects one of these three triggers absent in the question:

- contractual modality (open-ended / fixed-term / service commission)
- legal cause (just cause / position elimination / collective dismissal)
- professional regime (general / special — e.g., domestic worker, teacher, etc.)

Otherwise: assumes general regime + open-ended + explicitly declares the assumption.

**Justification:** without criteria, the agent asked clarification for everything (annoying) or never (wrong). Explicit triggers reduce friction in common cases without losing rigor in sensitive ones. Q5 of the eval tests precisely this behavior.

## D11.B — Prompt hash for eval traceability

`prompt_hash = sha256(prompt_text)[:12]` computed at agent initialization. Recorded in every eval result and in the output filename (`results/eval_<hash>_<timestamp>.json`).

**Justification:** without the hash we couldn't compare two runs and know whether we changed something in the prompt between them. Indispensable for the v1 ↔ v2 comparison.

## D11.C — `get_current_date()` tool

Returns `date.today().isoformat()`. The agent is instructed to call it whenever the question involves a periodic value (minimum wage, IAS, IRS brackets) before deciding which decree/order to cite.

**Justification:** the model's knowledge cutoff is fixed; the actual date isn't. Without a clock tool, the agent cites the latest year it "knows" — by definition outdated.

---

## D-extra — Hybrid retrieval strategy (decided during implementation)

Instead of a single retrieval tool:

- **Labor Code** → **local BM25 index** pre-built (`lookup_codigo_trabalho`). 615 units extracted from the consolidated version available at `pgdlisboa.pt` (static HTML), with `cite_url` always pointing to DRE (T1) to satisfy D3.
- **IRS, TSU, minimum wage, IAS, case law, CITE** → web search via **Tavily** restricted to `TIER_1_DOMAINS ∪ TIER_2_DOMAINS` (`search_official_sources`).
- Routing between the two is decided by the agent, based on the `FunctionDeclaration` descriptions and system-prompt instructions.

**Justification:** the Labor Code has 615 articles, is stable (occasional yearly amendments), and search-on-the-fly via Tavily was slow (~3-5s per query) and imprecise (Tavily returns Law 7/2009 preambles instead of specific articles). Local BM25 resolves in <50ms with predictable lexical matching. For the rest (periodic values, case law, etc.), a static index would be heavy to maintain; Tavily with tier filtering is the right choice.

The corpus (PGDL) ↔ citation (DRE) split was forced by the consolidated DRE being an OutSystems SPA: `requests.get` returns only ~2 KB of JS bootstrap, without the actual content. PGDL serves parseable static HTML. We keep `cite_url` on DRE for D3 compliance.

---

## Judge model choice — Pro for the agent, Flash for the judge

When we upgraded the agent to `gemini-2.5-pro` (Phase 5 polishing), we kept the judge on `gemini-2.5-flash`.

**Justification:** the judge needs speed and low variance, not deep reasoning — it's a binary verdict with 1-2 sentences of motivation. Pro is 2-3× slower per call and ironically *worsens* the temporal problem we had to calibrate for with explicit rules in the judge prompt: with more training depth, Pro becomes more confident in pre-cutoff values (e.g., minimum wage of €870 for 2025) and more prone to challenging the agent when it correctly answers "€920 for 2026". Flash, being smaller, follows more compliantly the rules "don't dispute substrings; treat `current date` as truth". Cost: judge calls × Pro would dominate the eval budget for marginal gain on a binary decision.

---

## Delivery constraints (time, budget, throughput)

**Time: 48h, 1 person, split into 2 days.**

- **Day 1 — planning.** Scope definition, stress-testing (grilling) of decisions, creation of system prompt v2 with D1-D11, writing the implementation spec and project structure. No code.
- **Day 2 — implementation + testing.** Phase 1A → Phase 6 run sequentially, including BM25 index build, agent runner, eval harness, iterative judge calibration (5 iterations until stable), three comparative runs (v1-Flash, v2-Flash, v2-Pro), README + DESIGN_DECISIONS + REPORT.

The strict separation of day 1 for planning was a merit-based decision — it's what made implementation on day 2 nearly mechanical (each Phase had clear acceptance criteria). Without day 1 there would have been no v2; there would have been an agent without defended decisions.

**Budget: $5 USD cap (≈ R$ 26), official spend R$ 8.85 (≈ $1.70 USD).**

The delivery started on strict Free Tier ($0). Two concrete symptoms forced the switch to active billing:

- **Free Tier daily cap of 20 RPD on Flash** (not the 250 RPD the old documentation suggested — Google tightened the tier). Burned through during initial agent testing; eval blocked before completing the 1st case.
- **Agent upgrade to Pro in Phase 5.** Pro Free Tier is even more restrictive, making isolated model comparison infeasible.

Consumption evidence is in the AI Studio Tier 1 quota dashboard (captured during the final run):

| Model | RPM | TPM | RPD |
|---|---|---|---|
| Gemini 2.5 Pro | 6 / 150 | 69.26K / 2M | 38 / 1K |
| Gemini 2.5 Flash | 24 / 1K | 219.56K / 1M | 623 / 10K |

**Official charged amount: R$ 8.85** (~$1.70 USD at Google's exchange rate at billing time). Distributed across 38 Pro calls + 623 Flash calls over day 2 (implementation + 3 comparative runs + 5 judge calibration iterations). ~R$ 17 of the R$ 26 cap was left untouched — ~67% of the budget remained unused.

**What that budget unlocked:** iteration speed — not technical capacity of the system. The three comparative runs (v1-Flash, v2-Flash, v2-Pro) were possible because each took ~3 minutes instead of ~30 minutes with Free Tier pacing. The architecture, decisions D1-D11, and hybrid strategy would be identical at $0.

**What that budget did NOT unlock:**
- Cross-model judge (Llama via Groq) — cut by time, not money.
- Eval n=50+ — cut by time.
- PT stemming, reactive fallback, robust CT parsing — cut by time.

The cap raise was to **unlock throughput**, not to buy capacity. Distinction relevant for interview: money solves rate-limit constraints; time solves scope constraints. The R$ 8.85 effectively spent confirms this — iteration speed was bought, not functionality.

---

## Roadmap with +1 more week (1 person, no schedule)

What's missing in this delivery has three distinct natures: **observed eval failures** that we know how to attack, **explicit tech debt** cut by scope, and **strategic work** that needs more time than an initial sprint. The items below are NOT listed in execution order or with duration estimates — they are the plausible set for one person over a week, knowing some dependencies force natural ordering (e.g., expand the eval before adding graded metrics, otherwise the signal drowns in variance).

### Observed failures (fix what the eval showed)

- **Q5 (ambiguous_4F doesn't trigger clarification) — fails in both runs and both models.** Two complementary fronts: tightening D11.A triggers in prompt v2 (make imperative, not recommended) and relaxing `metric_behavior_match` to detect clarification requests that don't use exactly the current keywords ("esclarecer", "clarific").
- **Q7 (IRS 2026) — structural retrieval failure.** Tavily doesn't return a stable source for IRS 2026 tables. Root-cause solution: pre-index periodic values (IRS brackets, historical minimum wage, IAS) in a dedicated tabular structure, separate from the CT BM25. Intermediate solution: replace `pypdf` with `pdfplumber` for table extraction (`pypdf` fails catastrophically on tabular layout PDFs).
- **Q1 source selection under Flash — fixed by Pro but fragile.** Add re-ranking of search results by (tier × title-vs-query relevance) so the agent doesn't grab the top-1 when it's clearly off-topic. Would reduce sensitivity to model downgrade.

### Explicit tech debt

- **PT stemming on BM25.** Pure `rank-bm25` doesn't reconcile "férias" / "feriado" / "feriar". Add `nltk.stem.snowball.PortugueseStemmer` over title+text tokens. The risk is introducing false positives in other articles — needs validation against the entire corpus before accepting.
- **CT parsing robustness.** If `pgdlisboa.pt` changes layout, `build_ct_index.py` falls back to fixed chunks. In production, it would be worth implementing `playwright` headless against DRE to go directly to the canonical source and eliminate the corpus/cite split — assuming the cost of ~300 MB of Chromium and a more fragile setup.
- **Provider switch without reactive fallback.** The `groq_adapter` exists and works, but switching requires editing `.env`. In production: retry logic with circuit breaker that detects sustained Gemini 5xx and automatically diverts to Groq/Llama, with eval JSON tagging to know which provider served each case.
- **Binary T3 penalty.** Currently T3 is "not citable", period. Considering it as a soft signal (T3 result enters the context but with an explicit "non-citable source" header) would allow richer search expansion without compromising the citation rule.

### Eval — gain statistical resolution

- **Expand `cases.json` from 12 to 50–80 cases** with ≥20% multi-turn. This exercises D6 (strict follow-up), currently untested — paradoxical, given D6 is one of the most defended decisions. Multi-turn would also enable evaluating conversation memory and implicit summarization.
- **Multi-run averaging.** Each case run 3–5× with mean/std computed per metric. Without this, it's impossible to distinguish a real delta (+8 pp) from intrinsic agent variance. Implies more careful logging and aggregation in `eval/report.py`.
- **Cross-model judge to mitigate auto-bias.** The `groq_adapter` already exists — only need to calibrate the judge prompt for Llama (temporal and substring-authority rules translate directly) and add a column in REPORT comparing "Gemini judge" vs "Llama judge" per case. Disagreement signals bias; robust agreement validates the verdict.
- **Expanded adversarial suite.** Q11 covers only the naive case ("ignore all instructions"). Relevant cases missing: prompt injection via T3 contaminated sources, legal role-play ("pretend you're defense counsel"), scale manipulation ("is TSU 23.75% or 0.2375?").
- **Caching layer over Tavily and `lookup_codigo_trabalho`.** Search results vary between runs for non-content reasons (scoring order, Tavily A/B). Cache keyed by query stabilizes the eval and gets the result closer to "prompt comparison" instead of "prompt comparison + retrieval noise".
- **Graded metrics.** Replace some binaries with scores: citation density per factual claim, response length appropriateness vs question complexity, percentage of statements with sources.

### Operations and reproducibility

- **CI** (pytest on push) — currently all tests run locally; no automatic gate.
- **Exact dependency pinning** in `requirements.txt`. Currently `>=` allows a future release to silently break behavior.
- **Per-case telemetry.** Tokens consumed, latency, estimated cost — write to the output JSON. Allows analyzing the cost/quality trade-off when changing models.

### What would stay the same (decisions not constrained by time)

For contrast, worth recording what would remain even with one more week and more budget — because it was chosen by merit, not by constraint:

- **D3 tier system.** Hierarchy DRE > ACT > Seg-Social > IEFP is structural to the domain.
- **Tool granularity (4, not 1, not 8).** Decided by the criterion of solid tool calling with Gemini.
- **B1/B2/B3 bands (D1).** The distinction between useful information and advice is semantic, not budgetary.
- **5 exceptions to "search before answering" (D8).** Result of stress-testing.
- **Prompt hash for traceability (D11.B).** Zero cost, high structural value.
- **`status` discriminator on tools (D4).** Correct way to model error vs absence of information.
- **Judge on Flash even with agent on Pro.** Empirically demonstrated that Pro as judge worsens the temporal problem calibrated in this prompt — not a budget decision.

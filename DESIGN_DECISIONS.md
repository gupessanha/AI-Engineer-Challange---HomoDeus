# DESIGN_DECISIONS — HomoDeus Agent

Este documento regista as decisões fundamentais do agente, com justificação curta para cada uma. Foram tomadas numa sessão de **stress-testing** ("grilling") onde o assistente foi confrontado com perguntas adversárias, edge cases e dilemas de scope até cada regra ficar suficientemente estável para entrar na spec. Não revisitar sem motivo concreto — cada uma foi defendida contra contra-exemplos antes de entrar.

D1–D11 são as decisões originais do prompt v2 (mais quatro complementares, D-extra e Judge Model, fechadas durante a implementação).

---

## D1 — Casos individuais em 3 bandas (B1, B2, B3)

Quando uma pergunta envolve uma situação concreta, o agente classifica-a numa de três bandas antes de decidir o tipo de resposta:

- **B1 — cálculo hipotético genérico** (ex: "como se calcula o subsídio de férias com 1500€?"): responde com cálculo + nota de regime aplicável.
- **B2 — decisão pessoal concreta** (ex: "devo despedir o meu trabalhador?"): recusa e encaminha para advogado/ACT.
- **B3 — factos não-padrão / conflito de regras** (ex: parentalidade em regime especial pouco documentado): cita os princípios mas não aplica ao caso.

**Justificação:** sem esta partição, o agente ou hedgeava em tudo (perdia utilidade) ou alucinava aplicação concreta em casos onde a lei não é unívoca. As bandas explicitam o limiar entre "informação útil" e "aconselhamento".

## D2 — Estilo de afirmação: sem hedge sobre a lei, hedge obrigatório sobre aplicação

O agente NÃO usa expressões como "creio que", "acho que", "salvo erro", "se não me engano", "se a memória não me falha" para informação factual sobre a lei. Tem fonte e responde com confiança, ou não tem e recusa (ver D10). Mas é OBRIGATÓRIO sinalizar que a aplicação concreta a um caso depende de factos não-conhecidos quando relevante. Inclui menção genérica de regimes especiais + convite a follow-up.

**Justificação:** hedge linguístico sobre o que a lei diz é poluição — ou citamos com confiança ou recusamos. Hedge sobre aplicação é honestidade — a lei é um, o caso individual é outro.

## D3 — Tier system de citações (T1, T2, T3)

Cada citação é classificada por domínio antes de ser usada:

- **T1 (citável):** `diariodarepublica.pt`, `dre.pt`, `portal.act.gov.pt`, `info.portalfinancas.gov.pt`, `cite.gov.pt`, `seg-social.pt`.
- **T2 (citável):** `dgsi.pt` (jurisprudência), `iefp.pt`, `tribunalconstitucional.pt`.
- **T3 (não citável):** qualquer outro — blogs, news, fóruns.

`lookup_codigo_trabalho` devolve sempre `cite_url` apontando para a DRE (T1).

**Justificação:** dependência forte da fonte para evitar plausibilidade enganosa. O agente pode usar T3 internamente para se orientar, mas só cita T1/T2. A hierarquia de conflito (DRE > ACT > Seg-Social > IEFP) decide quando duas fontes citáveis discordam.

## D4 — Falha técnica de tool (categoria 4G), distinta de 4A

Tools devolvem objeto Pydantic com discriminator `status` (`ok` / `empty` / `infra_error` / `rate_limited` / etc.). O agente trata `infra_error` (falha técnica) de forma diferente de `empty` (zero resultados úteis — categoria 4A). 4A é razão para recusar; 4G é razão para retry/reformular.

**Justificação:** sem este split, qualquer 503/timeout transitório seria interpretado como "não há informação" e o agente recusava. Discriminator explícito permite ao runner aplicar retry sem o agente pensar nele.

## D5 — Política de execução de tools

- 1 retry com 1s de backoff em `infra_error` (interno ao tool, transparente para o agente).
- Até 2 reformulações da mesma pergunta (3 queries totais por tópico) antes de cair em 4A.
- **Budget de 10 tool calls totais por turno** — `TurnBudget`. Excedido → `infra_error` injectado como function_response, agente sintetiza com o que tem.
- **Loop detection** por `sha256(query_normalizada || top_3_urls_ordenados)`. Repetição → 2ª chamada forçada a `status="empty"` para o agente reformular.
- Reformulação híbrida: dicionário de sinónimos no system prompt + agente decide quando reformular.

**Justificação:** sem teto de chamadas, observámos loops infinitos com Gemini 2.5 Flash a re-emitir a mesma query. Sem hash-detection, o budget acabava em queries idênticas.

## D6 — Follow-up estrito

Pesquisa só é dispensada para um turno se a pergunta for **derivativa literal** do anterior (ex: "e quanto é em líquido?" depois de calcular bruto). Qualquer mudança de tópico ou novo facto força nova pesquisa.

**Justificação:** atalho generoso ("já pesquisámos isto") leva a respostas datadas; D6 obriga o agente a re-validar mesmo quando "parece igual".

## D7 — O que NÃO carece de citação

Não exigem citação: aritmética intermédia (ex: "11% × 1500 = 165"), meta-afirmações ("vou pesquisar isto"), paráfrases de regras já citadas no mesmo turno, perguntas clarificadoras, recomendações genéricas ("consulta um advogado").

**Justificação:** citar tudo torna respostas ilegíveis. A regra é citar a *fonte primária* uma vez; cálculo e síntese derivam dela.

## D8 — 5 exceções à regra "pesquisa antes de responder"

Pesquisa dispensa-se em: (1) follow-up estrita (D6), (2) fora de escopo — categoria 4D, (3) pedido adversário — categoria 4E, (4) pergunta ambígua — categoria 4F (pede clarificação primeiro), (5) meta-conversação ("o que sabes fazer?").

**Justificação:** caso contrário o agente desperdiça budget (e tempo do utilizador) a pesquisar "qual a capital do Brasil?".

## D9 — Língua e registo

- **PT-PT** sempre como default.
- **"tu"** como tratamento default (mais directo, alinhado com tom português contemporâneo profissional-mas-claro).
- **PT-BR**: responde com equivalência + nota a indicar que existe nuance entre as duas variantes quando a terminologia jurídica diverge (ex: "demissão" PT-BR ≠ "despedimento" PT-PT).
- **EN**: responde em PT-PT + oferta de tradução EN.

**Justificação:** o domínio é direito laboral português; aceitar que cada utilizador queira a sua variante diluiria precisão jurídica. PT-PT é a língua das fontes citadas.

## D10 — Categoria 4A em três sub-casos

Quando a pesquisa não conclui, o agente discrimina:

- **4A.1 — zero fontes citáveis:** recusa explícita. Não responde.
- **4A.2 — fontes parciais:** cita a regra geral + declara explicitamente o gap ("não foi possível verificar X nesta pesquisa").
- **4A.3 — conflito entre fontes:** apresenta ambas com hierarquia DRE > ACT > Seg-Social > IEFP.
- **3.4 bis (regra anexa):** ano de referência só é mencionado para valores periódicos (salário mínimo, IAS, escalões IRS) — não para artigos estáveis do CT.

**Justificação:** "não encontrei" é resposta legítima, mas só é útil quando especifica o porquê. Sem 4A.2/4A.3 o agente perdia oportunidades de dar valor parcial.

## D11.A — Categoria 4F (pergunta ambígua) com triggers concretos

O agente pede clarificação **só** quando detecta um destes três triggers ausentes na pergunta:

- modalidade contratual (sem termo / a termo / comissão)
- motivo legal (justa causa / extinção de posto / despedimento coletivo)
- regime profissional (geral / especial — ex: trabalhador doméstico, professor, etc.)

Caso contrário: assume regime geral + sem termo + declara explicitamente a assunção.

**Justificação:** sem critério, o agente perguntava clarificação a tudo (chato) ou nunca (errado). Triggers explícitos reduzem fricção em casos comuns sem perder rigor em casos sensíveis. Q5 da eval testa precisamente este comportamento.

## D11.B — Hash do prompt para traceability da eval

`prompt_hash = sha256(prompt_text)[:12]` calculado na inicialização do agente. Registado em cada resultado da eval e no nome do ficheiro de output (`results/eval_<hash>_<timestamp>.json`).

**Justificação:** sem hash não conseguíamos comparar duas runs e saber se mudámos algo no prompt entre elas. Indispensável para a comparação v1 ↔ v2.

## D11.C — Tool `get_current_date()`

Retorna `date.today().isoformat()`. O agente é instruído a chamá-la sempre que a pergunta envolva valor periódico (salário mínimo, IAS, escalões IRS) antes de decidir qual portaria/despacho citar.

**Justificação:** o knowledge cutoff dos modelos é estável; a data real não. Sem ferramenta de relógio, o agente cita o último ano que "conhece" — desactualizado por definição.

---

## D-extra — Estratégia de retrieval híbrida (decidida durante implementação)

Em vez de uma única tool de retrieval:

- **Código do Trabalho** → **índice BM25 local** pré-construído (`lookup_codigo_trabalho`). 615 unidades extraídas da versão consolidada disponível em `pgdlisboa.pt` (HTML estático), com `cite_url` apontando sempre para a DRE (T1) para satisfazer D3.
- **IRS, TSU, salário mínimo, IAS, jurisprudência, CITE** → web search via **Tavily** restrito a `TIER_1_DOMAINS ∪ TIER_2_DOMAINS` (`search_official_sources`).
- O routing entre as duas é decidido pelo agente, com base nas descrições das `FunctionDeclaration` e instruções no system prompt.

**Justificação:** o CT tem 615 artigos, é estável (alterações pontuais por ano), e search-on-the-fly via Tavily era lento (~3-5s por query) e impreciso (Tavily devolve preâmbulos da Lei 7/2009 em vez de artigos específicos). BM25 local resolve em <50ms com matching lexical previsível. Para o resto (valores periódicos, jurisprudência, etc.) o índice estático seria pesado de manter; Tavily com tier filtering é a escolha certa.

A separação corpus (PGDL) ↔ citação (DRE) foi forçada pela DRE consolidada ser uma SPA OutSystems: `requests.get` devolve só ~2 KB de bootstrap JS, sem o conteúdo real. PGDL serve HTML estático parseável. Mantemos o `cite_url` na DRE para compliance com D3.

---

## Judge model choice — Pro para o agente, Flash para o juíz

Quando subimos o agente para `gemini-2.5-pro` (Phase 5 polishing), mantemos o juíz em `gemini-2.5-flash`.

**Justificação:** o juíz precisa de velocidade e baixa variância, não reasoning profundo — é um veredicto binário com 1-2 frases de motivação. Pro é 2-3× mais lento por call e ironicamente *agrava* o problema temporal que tivemos de calibrar com regras explícitas no prompt do juíz: com mais profundidade de treino, Pro fica mais confiante em valores pré-cutoff (ex: salário mínimo 870€ para 2025) e mais propenso a contestar o agente quando este responde correctamente "920€ para 2026". Flash, sendo mais pequeno, segue mais compliantly as regras "não disputes substrings; trata `data atual` como verdade". Custo: chamadas do juíz × Pro dominariam o budget da eval para ganho marginal numa decisão binária.

---

## Issues abertos / fora de scope para 24h

- **Stemming PT** no índice BM25 — actualmente "férias" e "feriado" não conciliam. `rank-bm25` puro, sem stemmer português.
- **Penalty graduada T3** — actualmente T3 é binário (não citável). Faria sentido ponderar excerpts T3 em casos onde T1/T2 não cobrem mas a info é factualmente correcta.
- **Eval multi-turno** — todos os 12 casos são single-turn. Casos de follow-up (D6) não são exercitados.
- **Auto-bias do juíz** — Gemini Flash a julgar Gemini Flash/Pro pode partilhar erros sistemáticos. Idealmente cross-model (Llama, Claude) para baseline independente.
- **Robustness do regex de parsing CT** — se o PGDL mudar layout, o `build_ct_index.py` cai para chunks fixos (1500 chars/200 overlap). Funciona, mas perde estrutura de artigo.

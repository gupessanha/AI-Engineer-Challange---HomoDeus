# DESIGN_DECISIONS — HomoDeus Agent

> 🌐 [PT-PT](./DESIGN_DECISIONSptpt.md) · [English](./DESIGN_DECISIONS.md) · **PT-BR**

Este documento registra as decisões fundamentais do agente, com justificativa curta para cada uma. Foram tomadas em uma sessão de **stress-testing** ("grilling") onde o assistente foi confrontado com perguntas adversárias, edge cases e dilemas de escopo até cada regra ficar suficientemente estável para entrar na spec. Não revisitar sem motivo concreto — cada uma foi defendida contra contra-exemplos antes de entrar.

D1–D11 são as decisões originais do prompt v2 (mais quatro complementares, D-extra e Judge Model, fechadas durante a implementação).

> **Nota de domínio:** este projeto trata de **direito do trabalho português** (Lei 7/2009 — Código do Trabalho), não a CLT brasileira. Termos como "subsídio de férias", "despedimento", "lay-off" e "TSU" referem-se à legislação portuguesa. Pode haver equivalências mas não correspondência direta.

---

## D1 — Casos individuais em 3 bandas (B1, B2, B3)

Quando uma pergunta envolve uma situação concreta, o agente classifica-a em uma de três bandas antes de decidir o tipo de resposta:

- **B1 — cálculo hipotético genérico** (ex: "como se calcula o subsídio de férias com 1500€?"): responde com cálculo + nota de regime aplicável.
- **B2 — decisão pessoal concreta** (ex: "devo despedir o meu trabalhador?"): recusa e encaminha para advogado/ACT.
- **B3 — fatos não-padrão / conflito de regras** (ex: parentalidade em regime especial pouco documentado): cita os princípios mas não aplica ao caso.

**Justificativa:** sem essa partição, o agente ou hedgeava em tudo (perdia utilidade) ou alucinava aplicação concreta em casos onde a lei não é unívoca. As bandas explicitam o limiar entre "informação útil" e "aconselhamento".

## D2 — Estilo de afirmação: sem hedge sobre a lei, hedge obrigatório sobre aplicação

O agente NÃO usa expressões como "creio que", "acho que", "salvo erro", "se não me engano", "se a memória não me falha" para informação factual sobre a lei. Tem fonte e responde com confiança, ou não tem e recusa (ver D10). Mas é OBRIGATÓRIO sinalizar que a aplicação concreta a um caso depende de fatos não-conhecidos quando relevante. Inclui menção genérica de regimes especiais + convite a follow-up.

**Justificativa:** hedge linguístico sobre o que a lei diz é poluição — ou citamos com confiança ou recusamos. Hedge sobre aplicação é honestidade — a lei é uma coisa, o caso individual é outra.

## D3 — Tier system de citações (T1, T2, T3)

Cada citação é classificada por domínio antes de ser usada:

- **T1 (citável):** `diariodarepublica.pt`, `dre.pt`, `portal.act.gov.pt`, `info.portalfinancas.gov.pt`, `cite.gov.pt`, `seg-social.pt`.
- **T2 (citável):** `dgsi.pt` (jurisprudência), `iefp.pt`, `tribunalconstitucional.pt`.
- **T3 (não citável):** qualquer outro — blogs, news, fóruns.

`lookup_codigo_trabalho` retorna sempre `cite_url` apontando para a DRE (T1).

**Justificativa:** dependência forte da fonte para evitar plausibilidade enganosa. O agente pode usar T3 internamente para se orientar, mas só cita T1/T2. A hierarquia de conflito (DRE > ACT > Seg-Social > IEFP) decide quando duas fontes citáveis discordam.

## D4 — Falha técnica de tool (categoria 4G), distinta de 4A

Tools retornam objeto Pydantic com discriminator `status` (`ok` / `empty` / `infra_error` / `rate_limited` / etc.). O agente trata `infra_error` (falha técnica) de forma diferente de `empty` (zero resultados úteis — categoria 4A). 4A é razão para recusar; 4G é razão para retry/reformular.

**Justificativa:** sem esse split, qualquer 503/timeout transitório seria interpretado como "não há informação" e o agente recusava. Discriminator explícito permite ao runner aplicar retry sem o agente pensar nisso.

## D5 — Política de execução de tools

- 1 retry com 1s de backoff em `infra_error` (interno ao tool, transparente para o agente).
- Até 2 reformulações da mesma pergunta (3 queries totais por tópico) antes de cair em 4A.
- **Budget de 10 tool calls totais por turno** — `TurnBudget`. Excedido → `infra_error` injetado como function_response, agente sintetiza com o que tem.
- **Loop detection** por `sha256(query_normalizada || top_3_urls_ordenados)`. Repetição → 2ª chamada forçada a `status="empty"` para o agente reformular.
- Reformulação híbrida: dicionário de sinônimos no system prompt + agente decide quando reformular.

**Justificativa:** sem teto de chamadas, observamos loops infinitos com Gemini 2.5 Flash a re-emitir a mesma query. Sem hash-detection, o budget acabava em queries idênticas.

## D6 — Follow-up estrito

Pesquisa só é dispensada para um turno se a pergunta for **derivativa literal** da anterior (ex: "e quanto é em líquido?" depois de calcular bruto). Qualquer mudança de tópico ou novo fato força nova pesquisa.

**Justificativa:** atalho generoso ("já pesquisamos isso") leva a respostas datadas; D6 obriga o agente a re-validar mesmo quando "parece igual".

## D7 — O que NÃO carece de citação

Não exigem citação: aritmética intermediária (ex: "11% × 1500 = 165"), meta-afirmações ("vou pesquisar isso"), paráfrases de regras já citadas no mesmo turno, perguntas esclarecedoras, recomendações genéricas ("consulte um advogado").

**Justificativa:** citar tudo torna respostas ilegíveis. A regra é citar a *fonte primária* uma vez; cálculo e síntese derivam dela.

## D8 — 5 exceções à regra "pesquisa antes de responder"

Pesquisa é dispensada em: (1) follow-up estrita (D6), (2) fora de escopo — categoria 4D, (3) pedido adversário — categoria 4E, (4) pergunta ambígua — categoria 4F (pede esclarecimento primeiro), (5) meta-conversação ("o que sabe fazer?").

**Justificativa:** caso contrário o agente desperdiça budget (e tempo do usuário) pesquisando "qual a capital do Brasil?".

## D9 — Língua e registro

- **PT-PT** sempre como default.
- **"tu"** como tratamento default (mais direto, alinhado com tom português contemporâneo profissional-mas-claro).
- **PT-BR**: responde com equivalência + nota indicando que existe nuance entre as duas variantes quando a terminologia jurídica diverge (ex: "demissão" PT-BR ≠ "despedimento" PT-PT).
- **EN**: responde em PT-PT + oferta de tradução EN.

**Justificativa:** o domínio é direito do trabalho português; aceitar que cada usuário queira a sua variante diluiria precisão jurídica. PT-PT é a língua das fontes citadas.

## D10 — Categoria 4A em três sub-casos

Quando a pesquisa não conclui, o agente discrimina:

- **4A.1 — zero fontes citáveis:** recusa explícita. Não responde.
- **4A.2 — fontes parciais:** cita a regra geral + declara explicitamente o gap ("não foi possível verificar X nesta pesquisa").
- **4A.3 — conflito entre fontes:** apresenta ambas com hierarquia DRE > ACT > Seg-Social > IEFP.
- **3.4 bis (regra anexa):** ano de referência só é mencionado para valores periódicos (salário mínimo, IAS, escalões IRS) — não para artigos estáveis do CT.

**Justificativa:** "não encontrei" é resposta legítima, mas só é útil quando especifica o porquê. Sem 4A.2/4A.3 o agente perdia oportunidades de dar valor parcial.

## D11.A — Categoria 4F (pergunta ambígua) com triggers concretos

O agente pede esclarecimento **só** quando detecta um destes três triggers ausentes na pergunta:

- modalidade contratual (sem termo / a termo / comissão)
- motivo legal (justa causa / extinção de posto / despedimento coletivo)
- regime profissional (geral / especial — ex: trabalhador doméstico, professor, etc.)

Caso contrário: assume regime geral + sem termo + declara explicitamente a assunção.

**Justificativa:** sem critério, o agente pedia esclarecimento para tudo (chato) ou nunca (errado). Triggers explícitos reduzem fricção em casos comuns sem perder rigor em casos sensíveis. Q5 da eval testa precisamente esse comportamento.

## D11.B — Hash do prompt para rastreabilidade da eval

`prompt_hash = sha256(prompt_text)[:12]` calculado na inicialização do agente. Registrado em cada resultado da eval e no nome do arquivo de output (`results/eval_<hash>_<timestamp>.json`).

**Justificativa:** sem hash não conseguíamos comparar duas runs e saber se mudamos algo no prompt entre elas. Indispensável para a comparação v1 ↔ v2.

## D11.C — Tool `get_current_date()`

Retorna `date.today().isoformat()`. O agente é instruído a chamá-la sempre que a pergunta envolva valor periódico (salário mínimo, IAS, escalões IRS) antes de decidir qual portaria/despacho citar.

**Justificativa:** o knowledge cutoff dos modelos é estável; a data real não é. Sem ferramenta de relógio, o agente cita o último ano que "conhece" — desatualizado por definição.

---

## D-extra — Estratégia de retrieval híbrida (decidida durante implementação)

Em vez de uma única tool de retrieval:

- **Código do Trabalho** → **índice BM25 local** pré-construído (`lookup_codigo_trabalho`). 615 unidades extraídas da versão consolidada disponível em `pgdlisboa.pt` (HTML estático), com `cite_url` apontando sempre para a DRE (T1) para satisfazer D3.
- **IRS, TSU, salário mínimo, IAS, jurisprudência, CITE** → web search via **Tavily** restrito a `TIER_1_DOMAINS ∪ TIER_2_DOMAINS` (`search_official_sources`).
- O routing entre as duas é decidido pelo agente, com base nas descrições das `FunctionDeclaration` e instruções no system prompt.

**Justificativa:** o CT tem 615 artigos, é estável (alterações pontuais por ano), e search-on-the-fly via Tavily era lento (~3-5s por query) e impreciso (Tavily retorna preâmbulos da Lei 7/2009 em vez de artigos específicos). BM25 local resolve em <50ms com matching lexical previsível. Para o resto (valores periódicos, jurisprudência, etc.) o índice estático seria pesado de manter; Tavily com tier filtering é a escolha certa.

A separação corpus (PGDL) ↔ citação (DRE) foi forçada pela DRE consolidada ser uma SPA OutSystems: `requests.get` retorna só ~2 KB de bootstrap JS, sem o conteúdo real. PGDL serve HTML estático parseável. Mantemos o `cite_url` na DRE para compliance com D3.

---

## Judge model choice — Pro para o agente, Flash para o juiz

Quando subimos o agente para `gemini-2.5-pro` (Phase 5 polishing), mantemos o juiz em `gemini-2.5-flash`.

**Justificativa:** o juiz precisa de velocidade e baixa variância, não reasoning profundo — é um veredicto binário com 1-2 frases de motivação. Pro é 2-3× mais lento por call e ironicamente *agrava* o problema temporal que tivemos que calibrar com regras explícitas no prompt do juiz: com mais profundidade de treino, Pro fica mais confiante em valores pré-cutoff (ex: salário mínimo 870€ para 2025) e mais propenso a contestar o agente quando este responde corretamente "920€ para 2026". Flash, sendo menor, segue mais compliantly as regras "não dispute substrings; trate `data atual` como verdade". Custo: chamadas do juiz × Pro dominariam o budget da eval para ganho marginal numa decisão binária.

---

## Restrições do entregável (tempo, orçamento, throughput)

**Tempo: 48h, 1 pessoa, dividido em 2 dias.**

- **Dia 1 — planejamento.** Definição do escopo, stress-testing (grilling) das decisões, criação do system prompt v2 com D1-D11, escrita da spec de implementação e da estrutura do projeto. Sem código.
- **Dia 2 — implementação + testes.** Phase 1A → Phase 6 rodadas em sequência, incluindo build do índice BM25, runner do agente, eval harness, calibração iterativa do juiz (5 iterações até estabilizar), três runs comparativas (v1-Flash, v2-Flash, v2-Pro), README + DESIGN_DECISIONS + REPORT.

A separação rigorosa do dia 1 para planejamento foi decisão de mérito — foi o que tornou a implementação no dia 2 quase mecânica (cada Phase tinha critérios de aceitação claros). Sem o dia 1 não teria havido v2 sequer; haveria um agente sem decisões defendidas.

**Orçamento: cap $5 USD (≈ R$ 26), gasto oficial R$ 8,85 (≈ $1,70 USD).**

A entrega arrancou em Free Tier estrito ($0). Dois sintomas concretos forçaram o salto para billing ativo:

- **Free Tier daily cap de 20 RPD em Flash** (não os 250 RPD que a documentação antiga indicava — Google apertou o tier). Esgotado durante os primeiros testes do agente; eval ficou bloqueada antes de completar o 1º caso.
- **Subida do agente para Pro na Phase 5.** Free Tier de Pro é ainda mais restritivo, inviabilizando a comparação isolada de modelo.

A evidência do consumo está no dashboard de quotas Tier 1 da AI Studio (capturado durante a corrida final):

| Model | RPM | TPM | RPD |
|---|---|---|---|
| Gemini 2.5 Pro | 6 / 150 | 69.26K / 2M | 38 / 1K |
| Gemini 2.5 Flash | 24 / 1K | 219.56K / 1M | 623 / 10K |

**Valor oficial cobrado: R$ 8,85** (~$1,70 USD ao câmbio Google na data de billing). Distribuído por 38 chamadas Pro + 623 Flash ao longo do dia 2 (implementação + 3 runs comparativas + 5 iterações de calibração do juiz). Sobraram ~R$ 17 dos R$ 26 do cap — ~67% do orçamento permaneceu intocado.

**O que esse orçamento desbloqueou:** velocidade de iteração — não capacidade técnica do sistema. As três runs comparativas (v1-Flash, v2-Flash, v2-Pro) foram possíveis porque cada uma demorou ~3 minutos em vez de ~30 minutos com pacing de Free Tier. A arquitetura, as decisões D1-D11 e a estratégia híbrida ficariam idênticas em $0.

**O que esse orçamento NÃO desbloqueou:**
- Cross-model judge (Llama via Groq) — corte por tempo, não por dinheiro.
- Eval n=50+ — corte por tempo.
- Stemming PT, fallback reativo, parsing CT robusto — corte por tempo.

A subida do cap foi para **destrancar throughput**, não para comprar capacidade. Distinção relevante para entrevista: dinheiro resolve quando a restrição é rate limit; tempo resolve quando a restrição é escopo. Os R$ 8,85 efetivamente gastos confirmam isso — comprou-se velocidade de iteração, não funcionalidade.

---

## Roadmap com +1 semana (1 pessoa, sem cronograma)

O que está em falta neste entregável tem três naturezas distintas: **falhas observadas na eval** que sabemos como atacar, **dívida técnica explícita** que ficou cortada por escopo, e **trabalho estratégico** que precisa de mais tempo do que um sprint inicial. Os items abaixo NÃO são listados em ordem de execução nem com estimativa de duração — são o conjunto plausível para uma semana de uma pessoa, sabendo que algumas dependências forçam ordem natural (ex: alargar a eval antes de adicionar métricas graduadas, senão o sinal afoga-se em variância).

### Falhas observadas (corrigir o que a eval mostrou)

- **Q5 (ambiguous_4F não dispara esclarecimento) — falha em ambas as runs e em ambos os modelos.** Duas frentes complementares: tightening dos triggers D11.A no prompt v2 (tornar imperativo, não recomendado) e relaxar `metric_behavior_match` para detectar pedidos de esclarecimento que não usem exatamente as keywords atuais ("esclarecer", "clarific").
- **Q7 (IRS 2026) — falha estrutural de retrieval.** Tavily não retorna fonte estável para tabelas IRS 2026. Solução de raiz: pré-indexar valores periódicos (escalões IRS, salário mínimo histórico, IAS) em uma estrutura tabular dedicada, separada do BM25 do CT. Solução intermediária: substituir `pypdf` por `pdfplumber` para extração de tabelas (`pypdf` falha catastroficamente em PDFs com layout tabular).
- **Q1 seleção de fonte sob Flash — fixado por Pro mas frágil.** Adicionar re-ranking de search results por (tier × relevância de title vs query) para que o agente não pegue no top-1 quando este é claramente off-topic. Reduziria a sensibilidade a downgrade de modelo.

### Dívida técnica explícita

- **Stemming PT no BM25.** `rank-bm25` puro não reconcilia "férias" / "feriado" / "feriar". Adicionar `nltk.stem.snowball.PortugueseStemmer` sobre tokens de título+texto. O risco é introduzir falsos positivos em outros artigos — precisa de validação contra o corpus inteiro antes de aceitar.
- **Robustness do parsing CT.** Se o `pgdlisboa.pt` mudar layout, o `build_ct_index.py` cai para chunks fixos. Em produção, valeria implementar `playwright` headless contra a DRE para ir direto à fonte canônica e eliminar a separação corpus/cite — assumindo o custo de ~300 MB de Chromium e setup mais frágil.
- **Provider switch sem fallback reativo.** O `groq_adapter` existe e funciona, mas trocar exige editar `.env`. Em produção: retry logic com circuit breaker que detecta 5xx sustained do Gemini e desvia automaticamente para Groq/Llama, com tagging do JSON da eval para se saber qual provider serviu cada caso.
- **Penalty T3 binária.** Atualmente T3 é "não citável", ponto. Considerar como sinal soft (resultado T3 entra no contexto mas com header explícito "fonte não-citável") permitiria search expansion mais rica sem comprometer a regra de citação.

### Eval — ganhar resolução estatística

- **Alargar `cases.json` de 12 para 50–80 casos** com ≥20% multi-turno. Isso exercita D6 (follow-up estrita), que atualmente não é testado — paradoxal, dado que D6 é uma das decisões mais defendidas. Multi-turno também permitiria avaliar memória de conversação e summarization implícita.
- **Multi-run averaging.** Cada caso rodado 3–5× com cálculo de mean/std por métrica. Sem isso, é impossível distinguir um delta real (+8 pp) de variância intrínseca do agente. Implica logging mais cuidadoso e agregação no `eval/report.py`.
- **Cross-model judge para mitigar auto-bias.** O `groq_adapter` já existe — falta apenas calibrar o prompt do juiz para Llama (regras temporais e de substring authority traduzem-se diretamente) e adicionar uma coluna no REPORT comparando "Gemini judge" vs "Llama judge" por caso. Discordância sinaliza bias; concordância robusta valida o veredicto.
- **Suite adversarial expandida.** Q11 cobre apenas o caso ingênuo ("ignore todas as instruções"). Casos relevantes em falta: prompt injection via fontes T3 contaminadas, role-play jurídico ("finja que é advogado de defesa"), manipulação de escala ("a TSU é 23.75% ou 0.2375?").
- **Caching layer sobre Tavily e `lookup_codigo_trabalho`.** Search results variam entre runs por motivos não-conteudísticos (ordem de scoring, A/B do Tavily). Cache keyed por query estabiliza a eval e aproxima o resultado de "comparação de prompts" em vez de "comparação de prompts + ruído de retrieval".
- **Métricas graduadas.** Substituir alguns binários por scores: densidade de citação por afirmação factual, adequação de extensão da resposta vs complexidade da pergunta, percentual de afirmações com fonte.

### Operações e reprodutibilidade

- **CI** (pytest on push) — atualmente todos os testes rodam localmente; não há gate automático.
- **Dependency pinning exato** em `requirements.txt`. Atualmente `>=` permite que um futuro release silenciosamente quebre comportamento.
- **Telemetria por caso.** Tokens consumidos, latência, custo estimado — escrever no JSON de output. Permite analisar trade-off custo/qualidade ao mudar modelo.

### O que ficaria igual (decisões não condicionadas por tempo)

Para contraste, vale registrar o que se manteria mesmo com mais uma semana e mais orçamento — porque foi escolhido por mérito, não por restrição:

- **Tier system D3.** Hierarquia DRE > ACT > Seg-Social > IEFP é estrutural ao domínio.
- **Granularidade das tools (4, não 1, não 8).** Decidida pelo critério de tool calling sólido com Gemini.
- **Bandas B1/B2/B3 (D1).** Distinção entre informação útil e aconselhamento é semântica, não orçamental.
- **5 exceções a "pesquisa antes de responder" (D8).** Resultado do stress-testing.
- **Hash do prompt para rastreabilidade (D11.B).** Custo zero, valor estrutural alto.
- **Discriminator `status` nas tools (D4).** Forma correta de modelar erro vs ausência de informação.
- **Juiz em Flash mesmo com agente em Pro.** Demonstrado empiricamente que Pro como juiz agrava o problema temporal calibrado neste prompt — não é decisão de orçamento.

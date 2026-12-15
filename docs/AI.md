# Camada de IA (etapas 7 e 7.1: multi-provedor)

A IA **explica**; o motor quantitativo **decide**. Claude recebe uma cópia imutável de um sinal já emitido, dos
indicadores calculados pelo motor e da qualidade dos dados, e devolve uma explicação estruturada em pt-BR.

## Regras invioláveis (cada uma tem teste)
| Regra | Como é garantida | Teste |
|---|---|---|
| IA não cria/altera/invalida sinais, indicadores, parâmetros, Risk Engine nem ordens | `app/ai` não importa `quant`, `guards`, `db`, `services`, `api`, `risk`…; entrada `frozen`; não há `commit`/escrita em `app/ai`; análise grava só em `ai_analyses` | `test_ai_isolation.py` |
| Motor/guardas/backtest/risco nunca importam a IA | varredura AST de imports | `test_ai_isolation.py`, `test_quant_independence.py` |
| IA fora do ar ⇒ motor segue | desabilitada, timeout e API caída: sinais continuam sendo criados/avaliados; `/signals/evaluate` faz 0 chamadas à IA | `test_ai_isolation.py` |
| Score nunca vira probabilidade | prompt proíbe + guarda de saída rejeita ("80% de chance", "garantido", "sem risco"…) | `test_ai_validation.py` |
| Sem recomendação/ordem | guarda rejeita "compre agora", "execute", "abra posição"… | `test_ai_validation.py` |
| Chave protegida | só `ANTHROPIC_API_KEY` no servidor; `repr=False`; mensagens de erro fixas (texto da exceção nunca é repassado); varredura do repositório e do frontend | `test_secrets.py`, `test_ai_client.py`, `safety.test.ts` |

## Arquitetura
```
Signal (DB) ─┐
Candles 5m ──┼─► services/analysis.py ─► AnalysisInput (imutável) ─► app/ai/client.py ─► Claude (SDK oficial)
Gate ────────┘     (lê; monta fatos)                                      │ saída estruturada (pydantic)
                                                                           ▼
                          validation.py (política) ─► services grava em ai_analyses (append-only) ─► API ─► Radar
```
- `app/ai/` (isolada): `schemas`, `prompt` (`PROMPT_VERSION`), `client`, `validation`, `pricing`.
- `app/services/analysis.py` (fora da IA): monta a entrada, calcula **no servidor** as "informações ausentes", aplica
  cache, limite por minuto e persiste.
- `app/risk/`: pacote reservado do Risk Engine (determinístico; teste proíbe import de IA).

## O que a IA responde
Por que o sinal foi gerado, fatores que sustentam, o que pode invalidar, riscos, e separa **fatos** (vêm dos dados),
**interpretações** e **informações ausentes** (lista montada pelo servidor: notícias, calendário, fluxo, correlação,
dados reais, indicadores sem valor). Campo `sufficiency` (SUFICIENTE/PARCIAL/INSUFICIENTE) sinaliza contexto fraco.

## Auditoria (`ai_analyses`, append-only por trigger)
Modelo solicitado e servido, `prompt_version`, `requested_at`, `data_as_of`, `input_hash` (SHA-256), `input_json`
(exatamente o que o modelo viu), `result_json`, avisos, status/erro, tokens, custo estimado, latência, `stop_reason`.

## Falhas
Timeout, API indisponível, limite de taxa, autenticação, recusa (`refusal`), resposta truncada/inválida, política
violada, circuito aberto (3 falhas seguidas ⇒ pausa 60 s) → status próprio, mensagem fixa em pt-BR, linha de auditoria,
**nenhum efeito no motor**. O SDK já faz 1 retentativa automática; o timeout padrão é 45 s.

## Endpoints
- `POST /api/v1/signals/{id}/analysis` `{refresh?}` — gera (ou reaproveita do cache: mesmo sinal + mesma entrada + mesmo prompt + mesmo modelo).
- `GET  /api/v1/signals/{id}/analysis` — última gravada (sem custo).
- `GET  /api/v1/ai/status` — habilitada?, modelo, circuito, nº de análises, tokens e custo acumulados.
- 429 acima de `AI_MAX_PER_MINUTE` análises novas por minuto.

## Custos estimados (por análise: ~2,2 mil tokens de entrada + ~2,5 mil de saída, incluindo raciocínio)
| Modelo | US$/MTok (ent./saída) | por análise | 100 análises |
|---|---|---|---|
| `claude-opus-5-5` (análises complexas) | 4 / 20 | ≈ US$ 0,059 | ≈ US$ 5,9 |
| `claude-sonnet-5-5` (padrão) | 2 / 10 | ≈ US$ 0,029 | ≈ US$ 2,9 |
| `claude-haiku-5-5` | 0,10 / 0,50 | ≈ US$ 0,0015 | ≈ US$ 0,15 |
O cache elimina repetição; o custo real fica em `GET /ai/status` e em cada linha de `ai_analyses`. Estimativa, não faturamento.

## Decisões / não feito
- Fallback server-side para recusas (`fallbacks`, beta) **não** foi habilitado: uma recusa vira status `RECUSADA`, sem trocar de modelo.
- Nenhuma chamada real à API foi feita no desenvolvimento (testes usam SDK falso e o SDK real com transporte simulado).

## Multi-provedor (7.1)
```
app/ai/result.py              status + AnalysisResult (independentes do fornecedor)
app/ai/provider.py            Protocol AnalysisProvider + BaseProvider (fluxo comum: breaker, recusa, truncamento, política)
app/ai/anthropic_provider.py  adaptador Anthropic (código da etapa 7, comportamento idêntico; `app.ai.client.AIClient` é alias)
app/ai/openai_provider.py     adaptador OpenAI, Responses API (`responses.parse`, `text_format=SignalExplanation`, `store=False`)
app/ai/budget.py              regras puras de orçamento
app/services/ai_factory.py    escolhe o provedor por AI_PROVIDER (fora de app.ai, que não importa a configuração)
```
- **Padrão: `AI_PROVIDER=anthropic`** até a OpenAI ser validada em chamada real.
- O SDK `openai` é **opcional** (`pip install -e ".[openai]"`), importado só ao criar o cliente real; ausente ⇒ provedor desabilitado com mensagem clara.
- A chave OpenAI só é enviada a `https://api.openai.com/v1` (`OPENAI_BASE_URL` do ambiente é ignorada de propósito).
- Modelo (`OPENAI_MODEL`): padrão **`gpt-6-luna`** (decisão aprovada após a comparação com `gpt-6.1-terra`, que segue disponível
  para testes, não como padrão). Preços (`OPENAI_PRICE_IN/OUT_PER_MTOK`) **não têm padrão**: sem preço, nenhuma chamada. O provedor padrão continua `anthropic`.

### Controle de custo e orçamento
1. **Custo desconhecido nunca chama** (`CUSTO_DESCONHECIDO`): vale para qualquer fornecedor/modelo sem preço.
2. **Pré-cheque pior-caso** antes de cada chamada: tokens de entrada estimados + teto de saída. Se `gasto + reservas em andamento + pior caso` passar do teto, a chamada **não sai** (`ORCAMENTO_ESGOTADO`). Reservas evitam estourar com pedidos simultâneos.
3. Tetos: `OPENAI_BUDGET_USD` (padrão **3,50**, acumulado por fornecedor), `ANTHROPIC_BUDGET_USD`, `AI_DAILY_BUDGET_USD` (dia UTC).
4. **Custo efetivo**: calculado a partir dos tokens que a API devolveu (as APIs não devolvem valor em dólar). Ficam gravados `usage_json` (uso bruto), os preços usados e `cost_usd`.
5. Cache e custos separados por **fornecedor e modelo**; `GET /ai/status` traz orçamento, restante, gasto do dia e quebra por modelo.
6. Falta de saldo no fornecedor (`insufficient_quota`) vira `SALDO_INSUFICIENTE`. Configure também um limite mensal no painel da OpenAI e desligue a recarga automática: é a proteção que não depende do nosso código.

### Documentação oficial consultada (developers.openai.com)
- IDs confirmados: `gpt-6-luna` e `gpt-6.1-terra` (modelos de raciocínio; Chat Completions e Responses suportadas).
- A documentação usa a **Responses API** com `text_format=` para saída estruturada; é o que o adaptador usa.
- Preços Standard (US$/MTok, entrada / entrada em cache / saída): luna 0,10 / 0,01 / 0,50; terra 1,00 / 0,05 / 5,00.
  (Batch tem 50% de desconto; não usado.) A página não diz se tokens de raciocínio são cobrados como saída; o cálculo
  assume que sim (`output_tokens` já os inclui), que é a hipótese conservadora.
- O custo local não aplica o desconto de entrada em cache: é uma estimativa levemente acima do real.
- `reasoning.effort` padrão do modelo é `medium`; o adaptador usa `low` (configurável) para conter custo.

### Primeira chamada real (gpt-6-luna)
Ver o relatório da etapa: pipeline completo funcionou (Responses API, tokens, custo, auditoria, orçamento); a resposta foi
barrada pela política (`REJEITADA_POLITICA`) e o motivo está em investigação.

## Barreira de política refinada e diagnóstico de rejeições (7.2)
- **Negação legítima passa**: "não existe garantia de lucro", "o score não é probabilidade de lucro", "não é recomendação de compra".
  A negação precisa estar na mesma oração, até 6 palavras antes do trecho, sem intensificador positivo no meio
  ("não é improvável uma **alta** chance…" continua barrado) e sem nova afirmação logo depois. Oração nova (vírgula, "mas", "e", "ou")
  zera o escopo: "não há risco de perda **e** o lucro é garantido" é rejeitado.
- **Sempre rejeitados**: promessa/garantia de lucro, probabilidade ou % de chance/acerto, "dinheiro fácil", "impossível perder",
  ordens e recomendações imperativas ("compre agora", "você deve vender", "recomendo comprar", "é hora de entrar").
- Números fora da entrada continuam sinalizados (`NUMERO_FORA_DOS_DADOS`).
- Cada violação registra a regra e o trecho exato que a disparou (diagnóstico).

### Respostas rejeitadas (migração 0004, `ai_rejected_outputs`)
- Guardadas **separadas** de `ai_analyses` (que segue 100% append-only), só quando a política barra a resposta.
- Conteúdo **saneado** (padrões de chave/token/Bearer/JWT viram `[REDIGIDO]`; texto e nº de itens limitados).
- **Sem acesso pela API**: nenhuma rota devolve o conteúdo; `/ai/status` mostra só a contagem. A leitura é operacional,
  direto no banco (`python -m scripts.ai_rejected list|show <id>|purge`); conceda SELECT apenas ao papel de operação.
- **Retenção**: `AI_REJECTED_RETENTION_DAYS` (padrão 7). Trigger no banco: UPDATE proibido; DELETE só após `expires_at`.
  A purga roda a cada nova análise e pelo script. `AI_STORE_REJECTED=false` desliga o armazenamento.

### Isenção x orientação (7.3)
A IA **não recomenda nem desaconselha operações**; explica fatos, riscos, limitações e incertezas.
- **Aceita (isenção):** "Esta análise não constitui recomendação de compra ou venda.", "Não se trata de recomendação de compra.",
  "Sem caráter de recomendação de compra." — negação + verbo de natureza (constitui/configura/representa/é/há/deve ser interpretado
  como…) colado ao substantivo "recomendação".
- **Rejeitada (orientação, a favor ou contra, com ou sem negação):** "Recomendo comprar", **"Não recomendo comprar"**,
  "Desaconselho vender", "Você deve vender", "Você não deve comprar", "Evite comprar", "É recomendável vender", "Não compre",
  "A análise não recomenda comprar".
- A isenção nunca acoberta uma orientação: "Não é recomendação de compra, **mas recomendo comprar**" é rejeitada.
- Efeito colateral aceito: a frase "a análise não recomenda comprar nem vender" também é barrada; use a forma de isenção acima.

## Normalização numérica e informações ausentes (7.4)
**Números.** A checagem `NUMERO_FORA_DOS_DADOS` compara cada número de `facts`/`indicators` com os valores da entrada.
Causa do falso positivo na chamada real: `1.863` e `0.617` eram lidos só como milhar (1863 e 617), ignorando o ponto decimal;
a tolerância também era frouxa (±0,5 para 3 casas). Agora:
- Formatos reconhecidos: pt-BR (`128.120,5`), internacional (`128,120.5`) e simples (`85.14`, `0,617`, `128300`), sem quebrar o token.
- Só o token ambíguo (um separador + exatamente 3 dígitos, ex. `1.863`) tem duas leituras (decimal ou milhar); **cada leitura só vale
  se bater com um valor da entrada**. Milhar nunca começa com zero (`0.617` nunca vira 617).
- Tolerância = meia unidade da última casa escrita: `85.1` aceita 85,14; `85.2`, `1.864`, `1863` ou `131.000` (ausentes) continuam sinalizados.

**Informações ausentes.** A lista do **servidor** é a oficial (`official_missing`): tipos não fornecidos (notícias, calendário, fluxo,
correlação, e "dados reais de mercado (a fonte é simulada)" só quando a fonte é simulada) + `Dado indisponível: <indicador>` para
cada indicador sem valor. A lista escrita pelo modelo **substitui-se, nunca soma-se**: não chega ao usuário (nem pela API) e fica
em `result_json.model_missing_information` só para auditoria. Fatos e interpretações do modelo permanecem separados e intactos.

## Estado de validação dos provedores (fim da Etapa 7)
| Provedor | Modelo | Implementação | Validação real |
|---|---|---|---|
| OpenAI | `gpt-6-luna` (padrão da integração) | concluída | **feita** (chamada única, custo ~US$ 0,0005; comparação com `gpt-6.1-terra`, que segue disponível, mas não é padrão) |
| Anthropic | `claude-sonnet-5-5` (provedor padrão, `AI_PROVIDER=anthropic`) | concluída (`max_retries=0`, endpoint fixo) | **PENDENTE**: exige saldo no Console e `ANTHROPIC_API_KEY` como variável de ambiente; pré-cheque offline e script de chamada única já preparados (teto da execução: US$ 0,10) |

Sem chave ou sem saldo, a IA fica indisponível, mas o motor quantitativo, os sinais e o Risk Engine seguem normais.

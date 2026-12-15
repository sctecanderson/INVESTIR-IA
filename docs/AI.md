# Camada de IA (etapa 7)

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

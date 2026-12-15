# Backend (etapa 6)

## Execução local
```bash
cp .env.example .env && docker compose up -d          # PostgreSQL 16
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
export DATABASE_URL=postgresql+psycopg://investir:<senha>@127.0.0.1:5432/investir_ia
alembic upgrade head
SIM_CONTROLS=true uvicorn app.main:app_factory --factory --port 8000
cd ../frontend && npm run dev          # usa o backend via proxy (/api → :8000)
npm run dev:mock                       # alternativa: dados 100% locais, sem backend
```

## Endpoints (`/api/v1`)
| Método | Rota | Descrição |
|---|---|---|
| GET | `/health` | Estado da API e do banco |
| GET | `/instruments` | WIN e WDO (tick, valor do ponto) |
| GET | `/candles?symbol&timeframe&limit` | Candles 1m/5m/15m/60m + proveniência |
| GET | `/quotes` | Cotações simuladas de WIN e WDO |
| GET | `/market/conditions` | Regime (tendência/lateral/alta volatilidade), ATR, volume relativo |
| GET | `/signals?symbol` | Sinais abertos (WATCHING/BUY/SELL) |
| GET | `/signals/history?symbol&status&limit&offset` | Histórico paginado, com versões e trilha de estados |
| GET | `/signals/{id}` | Detalhe de um sinal |
| GET | `/signals-blocked` | Auditoria de gerações bloqueadas |
| GET | `/data/status` | Frescor, qualidade e se o gate permite sinais |
| POST | `/signals/evaluate` | Roda o motor (sempre atrás do gate) |
| GET/POST | `/simulation`, `/simulation/advance`, `/simulation/stall`, `/simulation/reset` | Controle do simulador — **só com `SIM_CONTROLS=true`** |
| WS | `/ws/stream` | `hello`, `tick`, `signal`, `blocked`, `data_status`; valida `Origin` |

| GET/POST | `/journal/operations...`, `/journal/stats`, `/journal/digest/weekly` | **Diário de Operações** (registro manual e simulado, append-only, idempotente). Contratos, erros e filtros em [`JOURNAL.md`](JOURNAL.md#api-rest-etapa-82-commit-3) |

Não existe rota de ordens nem de corretora (teste `test_no_order_or_broker_routes_exist`).

## Banco (Alembic `0001`)
- `data_snapshots`: origem, modo, qualidade, `as_of` e problemas de validação (única por símbolo+fonte+modo+`as_of`).
- `signals`: sinal vigente; `public_id` gerado (`SIM-WIN-00001`), `dedupe_key` única (símbolo|estratégia|sessão), versões de estratégia e modelo, `snapshot_id` → dados que o embasaram.
- `signal_state_changes`: trilha **append-only** (trigger bloqueia UPDATE/DELETE).
- `signal_blocks`: tentativas bloqueadas pelo gate, com motivos e contagem de repetições.
- CHECK constraints: símbolo, estado, direção, score 0–100, modo e qualidade.

## Gate de sinais (`app/guards`)
Bloqueia (e audita) quando: origem ausente, timestamp sem fuso ou no futuro, dado mais velho que `DATA_MAX_AGE_S`, qualidade `UNVERIFIED`,
série de candles inválida (OHLC incoerente, duplicados, fora de ordem, NaN, fora do tick) ou histórico insuficiente.

## Independência do motor
`app/quant`, `app/guards` e `app/backtest` não importam `app.ai`, banco, API nem bibliotecas de rede (teste AST).

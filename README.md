# Dinho INVESTIR-IA

Plataforma web de inteligência de mercado para a B3 (foco: mini-índice **WIN** e mini-dólar **WDO**).
**Versão atual: demonstração com dados 100% simulados.** Sem cotações reais, sem corretora, sem execução de ordens.

## Estrutura
- `frontend/` React + TypeScript (estrito) + Vite + Tailwind + Lightweight Charts
- `backend/` Python: FastAPI + WebSocket + PostgreSQL (SQLAlchemy/Alembic), motor quantitativo, gate de dados, backtest (custos/validação)
- `shared/fixtures/` candles e valores de referência (golden) para a paridade TS × Python
- `docs/` decisões e segurança

## Como rodar
```bash
cd frontend && npm ci && npm run dev     # http://localhost:5173
cd frontend && npm test                   # Vitest
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]" && pytest
cp .env.example .env && docker compose up -d   # PostgreSQL de desenvolvimento
```

## IA (Claude)
Opcional. Sem `ANTHROPIC_API_KEY` o produto funciona igual (botão "Explicar com IA" informa que está desabilitada). Detalhes, arquitetura e custos em [`docs/AI.md`](docs/AI.md).

## Paridade de indicadores
`backend/app/quant/indicators.py` é a referência. `python -m scripts.generate_golden` regenera `shared/fixtures/*`;
`frontend/src/lib/indicators/parity.test.ts` exige que a versão TypeScript produza os mesmos valores (tolerância 1e-9).
O CI falha se as fixtures estiverem defasadas.

Veja `docs/BACKEND.md` (API, banco, execução integrada), `docs/SAFETY.md` e `docs/ARCHITECTURE.md`.

# Arquitetura (etapas 0–5)

- **DataProvider** (`frontend/src/data/DataProvider.ts`): contrato único; `MockProvider` hoje, provedor B3 validado no futuro.
- **Regime de mercado**: `classifyRegime` (TENDENCIA / LATERALIZACAO / ALTA_VOLATILIDADE) em TS e Python, com paridade testada.
- **Sinais**: carregam `strategyVersion`, `modelVersion`, histórico de estados e proveniência dos dados.
- **Backtesting (preparado)**: `backend/app/backtest/costs.py` (corretagem, spread, slippage por contrato) e `splits.py` (walk-forward com embargo).
- Próximas etapas: 6 backend FastAPI/WS/Postgres · 7 camada de IA · 8 módulos restantes · 9 e2e/acessibilidade.

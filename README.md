# Dinho INVESTIR-IA

Plataforma web de inteligência de mercado para a B3 (foco: mini-índice **WIN** e mini-dólar **WDO**).
**Versão atual: demonstração com dados 100% simulados.** Sem cotações reais, sem corretora, sem execução de ordens.

> **Aviso:** projeto educacional e de pesquisa, com dados simulados. Nada aqui é recomendação, oferta ou aconselhamento de investimento, e nenhuma ordem é enviada a corretora. Resultados simulados não garantem resultados reais. Sem licença de uso definida até o responsável decidir (todos os direitos reservados).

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

## Testar o Diário de Operações (API + PostgreSQL)
Requisitos: Python 3.13, Node, PostgreSQL 16 e `psql`. O Diário é registro **manual e simulado** (sem corretora, sem envio de ordens) e só funciona com o backend e o banco; em `npm run dev:mock` ele mostra "indisponível" de propósito.

1. Banco (no `psql`, como administrador; troque `SENHA`):
```sql
CREATE ROLE investir LOGIN PASSWORD 'SENHA';
CREATE DATABASE investir_ia OWNER investir;
```
2. Backend:
```bash
cd backend
python3.13 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
export DATABASE_URL="postgresql+psycopg://investir:SENHA@127.0.0.1:5432/investir_ia"
alembic upgrade head
SIM_CONTROLS=true uvicorn app.main:app_factory --factory --port 8000
```
3. Frontend (outro terminal):
```bash
cd frontend
npm ci
npm run dev
```
Abra `http://localhost:5173/diario`. Teste: registrar, abrir, encerrar, corrigir só um campo, anotar e cancelar; trilha de eventos, histórico (em janela estreita vira cartões), estatísticas e resumo semanal.

Custos usados nos cálculos (corretagem, spread, derrapagem) vêm da configuração do backend; os valores da homologação estão em [`docs/JOURNAL.md`](docs/JOURNAL.md). Testes E2E (Playwright, banco `*_test`) e o relatório de homologação: `docs/JOURNAL.md` e `docs/homologacao/RELATORIO.md`.

## IA (Claude)
Opcional. Sem `ANTHROPIC_API_KEY` o produto funciona igual (botão "Explicar com IA" informa que está desabilitada). Detalhes, arquitetura e custos em [`docs/AI.md`](docs/AI.md).

## Paridade de indicadores
`backend/app/quant/indicators.py` é a referência. `python -m scripts.generate_golden` regenera `shared/fixtures/*`;
`frontend/src/lib/indicators/parity.test.ts` exige que a versão TypeScript produza os mesmos valores (tolerância 1e-9).
O CI falha se as fixtures estiverem defasadas.

Veja `docs/BACKEND.md` (API, banco, execução integrada), `docs/SAFETY.md` e `docs/ARCHITECTURE.md`.

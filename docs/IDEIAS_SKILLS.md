# Análise: day-trader-skill e claude-trading-skills

Ambos foram lidos apenas (README); nenhum código foi copiado e nenhum repositório externo foi modificado.
Ambos são voltados a **ações dos EUA** (Yahoo Finance, FMP, SEC) e a fluxos conduzidos por skills de chat; o que serve ao DINHO são os **padrões**, não os dados.

## Incorporar (ou planejar)

| Ideia | Origem | Onde entra |
|---|---|---|
| Portão pré-operação (bloqueia sem plano, tamanho excessivo, "revenge trading", regime bloqueado) | pre-trade-discipline-gate | Centro de Risco (etapa 8) |
| Circuit breaker de perda diária/drawdown | drawdown-circuit-breaker | Centro de Risco (etapa 8) |
| Dimensionamento por contrato futuro (multiplicador, entrada e stop) | futures-position-sizer | Centro de Risco; WIN R$ 0,20/pt, WDO R$ 10/pt (já em `backtest/costs.py`) |
| Estado de regime que limita exposição ("novas entradas permitidas?") | exposure-coach, macro-regime-detector | Regime já classificado; falta ligar ao radar |
| Plano congelado + checagem intradiária offline | vcp-intraday-entry | Sinal imutável após emissão (já há histórico de estados) |
| Memória de teses e pós-análise de cada sinal | trader-memory-core, signal-postmortem | Diário de Operações + histórico de sinais |
| Revisão crítica de estratégia: sobreajuste, tamanho de amostra | edge-strategy-reviewer, backtest-expert | Relatório de robustez no Backtesting |
| Parada por padrão: papel/simulação por defeito, nada sem "sim" humano | day-trader-skill | Já alinhado (sem execução; autorização humana) |
| Digest semanal: expectativa, taxa de acerto, padrões | weekly-performance-digest | Diário (etapa 8) |
| Cenários de sessão por reamostragem das próprias barras | trader-timemachine | Backtesting, **mostrado como distribuição de resultados, nunca como "probabilidade de lucro"** |

## Descartar

- Screeners de ações (CANSLIM, VCP, dividendos, Stockbee, Finviz), fundamentos, 13F, IR/tributação dos EUA: fora do escopo WIN/WDO.
- Fontes de dados não licenciadas para a B3 (scraping do Yahoo, SEC EDGAR, FMP): a regra 12 exige validar o provedor antes.
- Executores de ordens e integrações com corretora (trader-broker, Alpaca): proibidos na v1.
- Opções, cripto, MT5/Expert Advisors, earnings: fora do escopo.
- Apresentar "odds" ou probabilidade de acerto a partir de simulação: conflita com a regra de score não calibrado.
- Orquestração por dezenas de skills no chat: o DINHO é uma aplicação com motor determinístico; o LLM só interpreta.

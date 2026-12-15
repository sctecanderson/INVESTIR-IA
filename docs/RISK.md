# Risk Engine (etapa 8.1)

Camada **determinística** que dimensiona a operação e decide se ela pode ser aberta. Apoio à decisão em ambiente
**simulado**: não executa nem envia ordens, não usa IA, não faz chamadas externas e só **lê** sinais.

## Arquitetura
```
app/risk/            biblioteca pura (somente stdlib: decimal, dataclasses, datetime, zoneinfo)
  params.py          RiskParams (capital, %, janelas, teto), ContractSpec (point_value, tick), to_decimal
  sizing.py          OrderPlan, validate_plan, size_position → Sizing
  breakers.py        ClosedTrade, daily_loss_status, drawdown_status, revenge_status
  gate.py            evaluate(...) → Decision (allowed, contracts, blocks, checks, params)
  errors.py          RiskConfigError (parâmetro inválido), RiskInputError (entrada operacional inválida)
app/services/risk.py ponte SOMENTE-LEITURA: lê um Signal (SELECT) e chama o Risk Engine
```
Isolamento (`tests/test_risk_isolation.py`): `app/risk` não importa IA, rede, banco, API, serviços, configuração,
motor quant, guardas nem backtest; nenhuma outra camada importa `app/risk` exceto `services/risk.py`.

## Parâmetros (todos configuráveis; padrões = demonstração, não valores de mercado)
> **Os valores padrão são DEMONSTRATIVOS e não são recomendação.** Isso inclui o drawdown máximo de **6%** e o teto de
> **5 contratos** (assim como capital, risco por operação, perda diária e janela pós-stop). Servem para exercitar o
> sistema em ambiente simulado; capital, limites e tamanho de posição são decisão do operador.

| Parâmetro | Variável | Padrão |
|---|---|---|
| Capital | `RISK_CAPITAL_BRL` | R$ 10.000 |
| Risco por operação | `RISK_PER_TRADE_PCT` | 1% |
| Perda diária máxima | `RISK_MAX_DAILY_LOSS_PCT` | 3% |
| Bloqueio após stop | `RISK_STOP_COOLDOWN_MIN` | 15 min (0 desliga) |
| Teto de contratos | `RISK_MAX_CONTRACTS` | 5 |
| Drawdown máximo | `RISK_MAX_DRAWDOWN_PCT` | 6% |
| Regimes bloqueados | `RISK_BLOCKED_REGIMES` | nenhum |

A especificação do contrato (R$/ponto, tick) é **entrada** do Risk Engine. O serviço usa as de demonstração do
backtest (WIN R$ 0,20/pt, tick 5; WDO R$ 10/pt, tick 0,5). **São especificações de DEMONSTRAÇÃO, não homologadas para
uso real** (`homologated=false`, estado `DEMONSTRACAO_NAO_HOMOLOGADA` em toda decisão): conferir com a B3/corretora
antes de qualquer uso real.

## Dimensionamento (`size_position`)
- distância até o stop **arredondada para cima** ao tick (nunca subestima o risco);
- `contratos = piso(orçamento / (distância × R$/ponto))`, depois `min(…, RISK_MAX_CONTRACTS)` (teto independente do risco);
- orçamento = risco por operação, reduzido pela folga restante da perda diária (`budget_cap`);
- compra: stop abaixo e alvos acima da entrada; venda: o inverso. `Decimal` em todo o cálculo (sem erro de ponto flutuante).

## Portão pré-operação (`evaluate`)
Todas as verificações rodam sempre; cada uma vira um `Check` e cada falha um `Block` com código estável:

| Código | Quando bloqueia |
|---|---|
| `DIRECAO_INVALIDA` | direção diferente de COMPRA/VENDA (inclui NEUTRO) |
| `PLANO_INCOMPLETO` | entrada, stop ou alvo ausente/ilegível |
| `PRECO_INVALIDO` | entrada ou stop ≤ 0 |
| `STOP_INCOERENTE` | stop do lado errado da entrada (ou igual) |
| `ALVO_INCOERENTE` | algum alvo do lado errado da entrada (ou igual/ilegível) |
| `CONTRATO_DIVERGENTE` | contrato não corresponde ao símbolo do plano |
| `SINAL_NAO_CONFIRMADO` | sinal fora de BUY/SELL (WATCHING, INVALIDATED, EXPIRED) |
| `REGIME_BLOQUEADO` | regime em `RISK_BLOCKED_REGIMES` |
| `CIRCUIT_BREAKER_DIARIO` | perda do dia ≥ limite (fronteira inclusiva; "dia" no fuso configurado, padrão America/Sao_Paulo) |
| `DRAWDOWN_MAXIMO` | queda pico→vale da curva acumulada ≥ limite (fronteira inclusiva) |
| `REVENGE_TRADING` | menos de N minutos desde a última operação encerrada no stop (com exatamente N já libera) |
| `TAMANHO_ZERO` | 1 contrato já excede o orçamento (omitido quando o circuit breaker já explica) |
| `TAMANHO_EXCEDIDO` | quantidade solicitada fora de 1..contratos permitidos |

`REGIME_BLOQUEADO` registra sempre o estado do regime: `SEM_LISTA_DE_BLOQUEIO` (nada configurado), `PERMITIDO`,
`BLOQUEADO` (único que bloqueia) ou `NAO_INFORMADO` (registrado à parte; não bloqueia).

## Plano calculado × decisão de risco × execução
`Decision.to_dict()` mantém as três etapas separadas, para nunca confundir cálculo com autorização ou com ordem:
- `calculated_plan`: só o dimensionamento (contratos calculados, risco, R/R); **não autoriza nada**;
- `risk_decision`: `allowed`/`status` (`PERMITIDA`/`BLOQUEADA`), `authorized_contracts` e os `blocks` com motivos;
- `execution`: sempre `executed: false`, `orders_sent: 0` (**execução inexistente** no projeto).

Também traz o `contract` usado, os `params`, as `checks` e `evaluated_at` para auditoria.
Bloqueado ⇒ `authorized_contracts = 0`. O histórico de operações encerradas é **informado por quem chama** (o Diário é a etapa 8.2).

## Fora do escopo desta subetapa
Diário de Operações (8.2), telas (8.3), endpoints HTTP, persistência de decisões e qualquer integração com corretora.

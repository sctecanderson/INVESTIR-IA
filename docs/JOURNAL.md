# Diário de Operações (etapa 8.2)

Registro **manual e simulado** de operações, com trilha append-only. Não executa nem envia ordens, não tem corretora,
rede nem IA. Este arquivo documenta, por ora, o domínio puro (`app/journal/`); banco, serviço e API entram nos commits
seguintes da etapa.

## Equivalência financeira com o backtest (`backtest.costs`)
O Diário (`app/journal/calc.py`) e o backtest (`app/backtest/costs.py`) usam **a mesma regra**:
- compra paga acima e venda recebe abaixo; spread e derrapagem sempre **contra** o operador;
- spread total dividido em metade por execução; derrapagem em ticks, por execução (2 execuções por operação);
- taxa por contrato e por lado (2 lados).

Isso foi verificado por custo isolado (taxa, spread e derrapagem, um de cada vez) e contra uma referência Decimal
exata (`tests/test_journal_calc_equivalence.py`).

### Diferença inevitável (intencional)
| | Backtest | Diário |
|---|---|---|
| Tipo numérico | `float` | `Decimal` (nenhum `float` no pacote; teste por AST) |
| Arredondamento | nenhum | cada parcela (bruto, taxas, execução) em centavos, meio-par, **antes** de somar |
| Parcelas | só o líquido | bruto, taxas, execução e líquido, que **fecham exatamente** |

Motivo: o backtest é simulação (velocidade, sem necessidade de centavos); o Diário é registro contábil (cada parcela é
auditável e a soma tem de bater). Consequência, com limites provados e testados:

| Comparação | Limite | Observado |
|---|---|---|
| backtest (float) × exato (Decimal) | ≤ 1e-9 (ruído de ponto flutuante) | ≈ 7e-11 |
| Diário (centavos) × exato (Decimal) | ≤ **R$ 0,015** por operação (3 parcelas × meio centavo) | ≤ R$ 0,008 em 200 mil casos com centavos nos preços |
| Diário × backtest, parcelas já em centavos (preços no tick, custos em centavos) | **0** | 0 |

Ou seja, a diferença contra o backtest é **só arredondamento a centavos**, nunca de regra, e some quando as parcelas já
são centavos. Entradas em `float` são lidas pela representação mais curta (`0.1` → `Decimal("0.1")`), não pela expansão
binária.

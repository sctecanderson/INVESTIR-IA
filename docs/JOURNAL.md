# Diário de Operações (etapa 8.2)

Registro **manual e simulado** de operações, com trilha append-only. Não executa nem envia ordens, não tem corretora,
rede nem IA. Este arquivo documenta o domínio puro (`app/journal/`, commit 1), a equivalência com o backtest e a persistência no
PostgreSQL (commit 2); a API entra no commit seguinte da etapa.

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

## Persistência no PostgreSQL (etapa 8.2, commit 2)
Migração `0005_journal` e serviço `app/services/journal.py`. **Ainda não há endpoints** (commit 3) nem frontend (8.3).

### Tabelas
| Tabela | Conteúdo |
|---|---|
| `journal_trades` | **Cabeçalho imutável**: símbolo, direção, contratos, plano (entrada, stop, alvos), vínculo opcional com sinal, rótulos, **snapshot do contrato** (`DEMONSTRACAO_NAO_HOMOLOGADA`) e **dos custos** usados, `mode='SIMULADO'`. `public_id` gerado pelo banco (`DIA-WIN-00001`). |
| `journal_events` | **Trilha append-only**: `REGISTRADA`, `ABERTA`, `ENCERRADA`, `CANCELADA`, `CORRIGIDA`, `NOTA`. Guarda horário **informado** (`occurred_at`) e horário de **gravação** (`recorded_at`, relógio do servidor), payload (preços como texto Decimal), motivo, evento corrigido e `result_snapshot` (resultado no momento da gravação). |

O **estado nunca é coluna**: é `project(cabeçalho, eventos)` a cada leitura (replay determinístico do domínio).

### O que o próprio banco garante (vale para qualquer cliente, mesmo com bug no serviço)
- **Append-only real**: trigger `forbid_mutation()` (a mesma das demais tabelas) recusa `UPDATE` e `DELETE` em cabeçalhos e eventos. `SELECT … FOR UPDATE` continua permitido (é só lock). `TRUNCATE` também é bloqueado (migração `0006`, ver abaixo).
- **Marcos únicos por operação** (índices únicos parciais): um `REGISTRADA`, um `ABERTA` e **um único evento terminal** (`ENCERRADA` ou `CANCELADA`).
- **Correção só na mesma operação**: FK composta `(trade_id, corrects_event_id) → (trade_id, id)`; `CORRIGIDA` sempre aponta um evento e nenhum outro tipo aponta.
- **Cabeçalho × histórico**: constraint trigger adiado recusa, no COMMIT, cabeçalho sem `REGISTRADA`; trigger de inserção recusa evento sem `REGISTRADA` anterior e `ENCERRADA` sem `ABERTA`.
- CHECKs de símbolo, direção, contratos (1..10000), modo, tipos, textos (≤ 500) e pares `request_id`/`request_hash`.

### Idempotência
`request_id` (≤ 80 caracteres) + hash SHA-256 canônico do conteúdo. Escopo: global na criação; **por operação** nos eventos.
- mesma chave e mesmo conteúdo → **nenhum evento novo**; devolve o evento original (`replayed=True`) e a operação **atual**;
- mesma chave com conteúdo diferente → `IdempotencyConflict`, nada é gravado;
- `occurred_at` entra no hash só quando informado (o padrão é o relógio do servidor, que muda a cada tentativa);
- `105.0` e `105` são o mesmo conteúdo (preços são normalizados antes do hash).
Sob concorrência, a perdedora de uma corrida na **criação** captura a violação do índice único e devolve o registro da vencedora; nos **eventos**, o lock da operação serializa e a segunda tentativa encontra a primeira.

### Concorrência e transições
Toda escrita numa operação começa com `SELECT … FOR UPDATE` do cabeçalho: escritas na **mesma** operação são **serializadas** e cada uma é validada pelo domínio contra o histórico já confirmado (duas ordens de fechamento simultâneas → uma `ENCERRADA` e `TransitionError` para as outras; fechar × cancelar → um único terminal). Operações diferentes não se bloqueiam. Os índices únicos são a **segunda barreira**: com o lock desligado de propósito, os testes pegam a falha, e os índices ainda impedem duplicidade.

### Tudo ou nada
Cada função do serviço é uma unidade de trabalho: valida **antes** de escrever, faz `commit` no sucesso e `rollback` em qualquer falha (inclusive falha no próprio commit). Criação = cabeçalho + `REGISTRADA` na mesma transação.

### Leitura
`get_trade`, `load_views` (filtros por símbolo/estado) e `as_of` (reproduz o que era **conhecido** naquele instante, por `recorded_at`; correções posteriores não reescrevem o passado).

### Isolamento
O serviço só **escreve** em `journal_*` (verificado capturando o SQL). A leitura de `signals` é um único `SELECT` (vínculo opcional e somente leitura; direção divergente vira aviso `DIVERGE_DO_SINAL`). Não importa Risk Engine, IA, quant, API nem rede; o Risk Engine não conhece o Diário (importar um nunca carrega o outro, verificado em processo limpo). A única ponte continua sendo `services/journal_risk.py` (somente leitura, só `ENCERRADA`).

### Configuração (variáveis de ambiente; padrão 0, nenhum valor de mercado embutido)
`JOURNAL_FEE_PER_CONTRACT_PER_SIDE`, `JOURNAL_SPREAD_POINTS`, `JOURNAL_SLIPPAGE_TICKS`, `JOURNAL_TIMEZONE` (`America/Sao_Paulo`), `JOURNAL_MIN_SAMPLE` (30). Valores inválidos (texto, negativo, NaN, infinito) impedem a inicialização. Preços aceitam até **4 casas decimais** (o banco é `NUMERIC(14,4)`; nada é arredondado em silêncio).

### TRUNCATE bloqueado (migração `0006`)
O PostgreSQL não dispara trigger de linha em `TRUNCATE`; por isso `journal_trades` e `journal_events` têm **trigger de statement** `BEFORE TRUNCATE` (`journal_forbid_truncate()`). Vale também em cascata: `TRUNCATE signals CASCADE` alcança `journal_trades` pela chave estrangeira e é recusado.

**Exceção controlada, só para limpeza de testes**, com duas travas que precisam valer juntas:
1. o banco atual tem nome terminado em `_test` (`journal_is_test_database()`), e
2. a transação ligou `SET LOCAL journal.allow_truncate = 'on'` (expira no fim da transação; qualquer outro valor é ignorado).

Em `investir_ia` (desenvolvimento) ou qualquer outro banco o bloqueio é incondicional: a variável é ignorada. Só a fixture `engine` de `tests/conftest.py` liga a variável (verificado por teste: nada em `app/` a menciona). `UPDATE`/`DELETE` **não** são liberados pela variável. Quem é dono da tabela ainda pode `DROP TRIGGER`/`ALTER TABLE ... DISABLE TRIGGER`: ação explícita de administrador, fora do alcance da aplicação.

### Precisão decimal
Todo preço (entrada, stop e alvos planejados; entrada/saída de `ABERTA`, `ENCERRADA` e `CORRIGIDA`) é validado **antes de qualquer INSERT**: positivo, finito, **no máximo 4 casas decimais** e menor que 10^10 (o banco é `NUMERIC(14,4)` e arredondaria em silêncio: `128000.12345` viraria `128000.1235`). Valor fora disso é **recusado**, nunca arredondado. Zeros à direita (`128000.00000`) são o mesmo valor e aceitos. `float` é lido pela representação mais curta; `0.1 + 0.2` (`0.30000000000000004`) é recusado. Nos eventos o preço é gravado como texto Decimal normalizado, nunca `float`.

### Cabeçalho imutável
O cabeçalho é escrito **uma única vez**, na criação. Abrir, encerrar, cancelar, corrigir, anotar e repetir pedidos idempotentes só **acrescentam eventos**; nenhum campo do cabeçalho é aceito como payload de evento; o modelo não tem coluna de estado; e o serviço não emite `UPDATE`/`DELETE` (o trigger também os recusaria).

# Diário de Operações (etapa 8.2)

Registro **manual e simulado** de operações, com trilha append-only. Não executa nem envia ordens, não tem corretora,
rede nem IA. Este arquivo documenta o domínio puro (`app/journal/`, commit 1), a equivalência com o backtest e a persistência no
PostgreSQL (commit 2) e a API REST (commit 3). O frontend é a etapa 8.3.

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

## API REST (etapa 8.2, commit 3)
Prefixo `/api/v1/journal`. Só **GET** e **POST** (append-only: PUT/PATCH/DELETE respondem 405). Tudo passa por `app/services/journal.py`; as rotas não tocam o banco. Sem ordens, sem corretora, sem IA. O recurso se chama `operations` (o termo `trade` é proibido em caminhos pela guarda de segurança da API).

### Endpoints
| Método e caminho | O que faz | Sucesso |
|---|---|---|
| `POST /operations` | Registra (PLANEJADA) | 201 |
| `GET /operations` | Lista com filtros e paginação | 200 |
| `GET /operations/{id}` | Detalhe com a trilha de eventos (`asOf` opcional) | 200 |
| `POST /operations/{id}/open` | Informa a entrada (PLANEJADA → ABERTA) | 201 |
| `POST /operations/{id}/close` | Informa a saída (ABERTA → ENCERRADA) | 201 |
| `POST /operations/{id}/cancel` | PLANEJADA → CANCELADA ou ABERTA → ANULADA (motivo obrigatório) | 201 |
| `POST /operations/{id}/corrections` | Anexa CORRIGIDA ao evento ABERTA/ENCERRADA; o original permanece | 201 |
| `POST /operations/{id}/notes` | Anexa nota (não muda o estado) | 201 |
| `GET /stats` | Estatísticas das ENCERRADAS; `groupBy=symbol\|direction\|exitReason\|strategy` | 200 |
| `GET /digest/weekly` | Resumo semanal ISO (`week=2026-W50`, padrão: semana atual; `symbol` opcional) | 200 |

`{id}` é o identificador público (`DIA-WIN-00001`); outro formato é 422.

### Contratos
- **Entrada estrita**: campos desconhecidos são recusados; só camelCase; sem coerção de tipos (`"3"` não é contratos, `true` não é preço); textos até 500 caracteres; `occurredAt`/`registeredAt` precisam de fuso. Cabeçalho, estado, contrato e custos **não** são aceitos de fora (os custos vêm das variáveis `JOURNAL_*`).
- **Saída**: preços e valores em R$ como **texto Decimal** (nunca `float`), horários com fuso. `mode` é sempre `SIMULADO` e o contrato sai marcado `DEMONSTRACAO_NAO_HOMOLOGADA`. Chaves do `payload` dos eventos também em camelCase.
- As escritas devolvem `{operation, event, replayed}`; `operation.events` traz a trilha completa.

### Idempotência
Cabeçalho `Idempotency-Key` (1..80 caracteres) em qualquer POST. Mesmo pedido repetido: **200** + `Idempotent-Replayed: true` + o evento original, sem gravar de novo. Mesma chave com conteúdo diferente: **409** `IDEMPOTENCY_CONFLICT`. Sem a chave, cada POST é um pedido novo. O cabeçalho de resposta é exposto via CORS para o navegador.

### Filtros (listagem e estatísticas)
`symbol`, `state` (só na listagem), `direction`, `exitReason`, `strategy`, `start`/`end` (com fuso; `[start, end)`; vale a hora de **saída** nas encerradas e a de **registro** nas demais), `asOf` (reproduz o que era conhecido naquele instante). Listagem: `limit` 1..500 (100), `offset`, `sort=recent|oldest`. `start >= end` é 422 `INVALID_PERIOD`. Em URLs, escreva o fuso como `Z` ou `%2B03:00`.

### Erros (um só formato, sem detalhes internos)
```json
{"error": {"code": "INVALID_TRANSITION", "message": "...", "details": [{"field": "body.contracts", "message": "..."}]}}
```
| Status | `code` | Quando |
|---|---|---|
| 404 | `OPERATION_NOT_FOUND`, `NOT_FOUND` | operação ou rota inexistente |
| 405 | `METHOD_NOT_ALLOWED` | PUT/PATCH/DELETE ou método errado |
| 409 | `INVALID_TRANSITION`, `IDEMPOTENCY_CONFLICT`, `CONFLICT` | transição proibida, chave reutilizada, barreira do banco |
| 422 | `VALIDATION_ERROR`, `INVALID_INPUT`, `INVALID_PERIOD` | contrato de entrada, regra do domínio (4 casas, lado do stop, horário futuro...), período |
| 503 | `DATABASE_UNAVAILABLE` | banco fora do ar |
| 500 | `INTERNAL_ERROR` | falha inesperada: mensagem fixa; o detalhe fica só no log do servidor |

Só as rotas do Diário usam este formato; o restante da API mantém o seu (`{"detail": ...}`).

### Concorrência
Valem as garantias do serviço, agora provadas por HTTP: oito fechamentos simultâneos geram um 201 e sete 409; a mesma chave em paralelo gera um evento e os demais recebem 200 de repetição; fechar × cancelar deixa um único terminal.

## Interface (Etapa 8.3)

Rota `/diario` (`frontend/src/modules/journal/`), consumindo somente a API `/api/v1/journal`:

- **Painel** (indicadores + operações recentes), **Histórico** (filtros de ativo, estado, direção, motivo de saída, estratégia e período; paginação), **Estatísticas** (`groupBy`) e **Resumo semanal**.
- **Registro manual** (WIN/WDO) e ações conforme `allowedEvents` da API: abrir, encerrar, cancelar (em ABERTA vira *anular*), anotar e corrigir eventos ABERTA/ENCERRADA com motivo. Não existe editar nem excluir.
- Preços e valores permanecem **texto Decimal** de ponta a ponta (`src/lib/decimal.ts`; sem `number`). Nada é recalculado no cliente: estado, resultado e estatísticas vêm da API.
- Cada envio usa `Idempotency-Key`; repetir o mesmo conteúdo (ex.: após falha de rede) reaproveita a chave.
- Em `VITE_DATA_SOURCE=mock` o Diário mostra indisponibilidade — nenhum dado fictício é fabricado.
- Executar: backend com `DATABASE_URL` + `uvicorn --factory app.main:app_factory`, e `VITE_DATA_SOURCE=api npm run dev`.

### Acabamento da 8.3

- Banner em `/diario`: "REGISTRO MANUAL E SIMULADO" (as demais páginas mantêm "DADOS FICTÍCIOS").
- Conflito 409 de estado: a operação é recarregada, a tela avisa e as ações passam a refletir o `allowedEvents` mais recente. A ação conflitante não é reenviada.
- `occurredAt` opcional na abertura e no encerramento: data/hora de Brasília (UTC-3), enviada com fuso explícito (`-03:00`); em branco, o corpo é idêntico ao anterior. Ordem dos eventos e horário futuro continuam sendo validados pela API.
- E2E (Playwright) contra backend + PostgreSQL de **teste**:

```bash
cd frontend
TEST_DATABASE_URL="postgresql+psycopg://USUARIO:SENHA@127.0.0.1:5432/investir_ia_test" npm run e2e
```

  O banco precisa terminar em `_test` (o setup recusa qualquer outro), recebe `alembic upgrade head` e é esvaziado antes de cada teste pela via controlada (`journal.allow_truncate`, aceita só em bancos `*_test`). Sobe a API na porta 8010 e o Vite na 5183. Requer `psql` e o venv do backend (`E2E_PYTHON` para outro interpretador; `E2E_CHROMIUM` para outro navegador). `E2E_SCREENSHOTS=1` regrava `docs/img-8-3/`.

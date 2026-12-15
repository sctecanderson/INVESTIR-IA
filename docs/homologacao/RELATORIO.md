# Homologação funcional do Diário de Operações

**Estado final (atualização de documentação):** este relatório foi atualizado para refletir a branch `anderson/etapa-8-3-diario-ui` em `811e29f`. Os defeitos F1, F2 e F4 e a configuração E2E do WebSocket (F3), encontrados na homologação, **foram corrigidos e aprovados** (ver "Correções posteriores"). Nenhum item permanece em aberto, exceto as limitações listadas ao final.

**Texto original da homologação** (a execução manual descrita abaixo ocorreu com o código em `365b411`): branch `anderson/etapa-8-3-diario-ui` (HEAD de código `365b411`), árvore limpa antes da homologação. Ambiente: PostgreSQL 16 local, banco **`investir_ia_test`** (esvaziado pela via controlada, só em `*_test`), API em :8010, Vite em :5183, Chromium (Playwright) em desktop 1280×900 e mobile 390×844. Custos configurados para a homologação: corretagem R$ 0,50/contrato/lado, spread 1 ponto, derrapagem 1 tick. Banco de desenvolvimento: **intocado** (0 operações, 0 eventos, migração 0006 antes e depois).

Reprodução: `docs/homologacao/run.cjs` (interface) e `docs/homologacao/api_checks.py` (API, banco, cálculo independente). Evidências brutas: `evidence-ui.json`, `evidence-api.json`; capturas em `img/`.

## Resultado por cenário

| Cenário | Resultado |
|---|---|
| A — WIN compra com lucro | **Aprovado** |
| B — WDO venda com prejuízo | **Aprovado** |
| C — Auditoria (nota + correção) | **Aprovado com ressalva** na execução original (F1); **F1 corrigido** em `2d88697` |
| D — Integridade (idempotência, conflito, concorrência) | **Aprovado** |
| E — Interface desktop/mobile | **Aprovado com ressalvas** na execução original (F2, F5); **F2 corrigido** em `cd1808d`; F5 (bundle) é só informativo |
| Segurança | **Aprovado** |

### Cálculos financeiros (UI = API = cálculo independente em Decimal reescrito no verificador)

Fórmula: bruto = pontos × R$/ponto × contratos; taxas = 2 × corretagem × contratos; execução = (spread + 2 × derrapagem × tick) × R$/ponto × contratos; líquido = bruto − taxas − execução; R = líquido ÷ risco inicial (|entrada − stop| × R$/ponto × contratos). WIN: R$ 0,20/ponto, tick 5. WDO: R$ 10/ponto, tick 0,5. Valores finais (após as correções do cenário C), cada par é *independente / API*:

| Operação | Lado | Preços | Pontos | Bruto | Custos | Líquido | R |
|---|---|---|---|---|---|---|---|
| DIA-WIN-00001 | COMPRA 2 ctr | 128000 → 128140 | 140 | 56.00 / 56.00 | 6.40 / 6.40 | 49.60 / 49.60 | 1.24 / 1.24 |
| DIA-WDO-00002 | VENDA 3 ctr | 5000 → 5010 | -10 | -300.00 / -300.00 | 63.00 / 63.00 | -363.00 / -363.00 | -1.21 / -1.21 |

Conferência manual dos valores iniciais exibidos na interface: **A** 150 pts × 0,20 × 2 = **60,00**; taxas 2×0,5×2 = 2,00; execução (1+2×1×5)×0,20×2 = 4,40; custos **6,40**; líquido **53,60**; R = 53,60/40 = **1,34**. **B** −9,5 pts × 10 × 3 = **−285,00**; taxas 3,00; execução (1+2×1×0,5)×10×3 = 60,00; custos **63,00**; líquido **−348,00**; R = −348/285 = **−1,22**. Após correções: A saída 128140 → bruto 56,00, líquido **49,60**; B entrada 5000 → bruto −300,00, líquido **−363,00**. Estatísticas: líquido total −313,40 = 49,60 + (−363,00) (verificado); frequência de ganhos 50,0%; fator de lucro 0,14 = 49,60/363,00 (conferido).

### C — Auditoria
- Nota e correção feitas pela interface. Eventos originais (REGISTRADA, ABERTA, ENCERRADA) **idênticos byte a byte** antes/depois; trilha cresceu de 3 para 5 eventos; CORRIGIDA aponta para o evento 3 e tem motivo; cabeçalho imutável; estado segue ENCERRADA com preço efetivo 128140, `corrections=1`, 1 nota; resultado recalculado.
- Correção da abertura de B (C2) também recalculou o resultado e preservou os originais.
- Banco (papel da aplicação): UPDATE/DELETE em `journal_events` e `journal_trades` e TRUNCATE foram **recusados** pelos gatilhos; contagens inalteradas (20/6 → 20/6).

### D — Integridade
- Mesma chave repetida: 201 e depois 200 + `Idempotent-Replayed: true`, mesma operação, total de operações +1 (não +2). Mesma chave com corpo diferente: 409 `IDEMPOTENCY_CONFLICT`. Nota repetida com a mesma chave: 1 evento.
- Duas abas na interface: aba B anula, aba A tenta encerrar → aviso "mudou de estado", dados recarregados, botões passam a só "Anotar"; trilha final REGISTRADA, ABERTA, CANCELADA (**nenhum ENCERRADA indevido**).
- Concorrência real: 10 encerramentos simultâneos com chaves diferentes → exatamente 1×201 e 9×409, **1 evento ENCERRADA**; 10 envios simultâneos com a mesma chave → 1×201 e 9×200 (repetidos), **1 evento**.

### E — Interface
- Desktop e mobile revisados: painel, registro, detalhe/trilha, histórico, filtros (ativo, estado), estatísticas por ativo, resumo semanal, estado vazio (painel e estatísticas), filtro sem resultado, erro de validação local (5 casas) e estado de erro de API.
- Mobile 390 px: **sem rolagem horizontal da página** em nenhuma tela (scrollWidth = 390); sem elementos vazando fora de contêineres rolantes.
- Valores financeiros: formato pt-BR, milhar com ponto, vírgula decimal, sinal explícito, perda/drawdown como módulo em cor neutra; nenhum `-0`; todos conferidos contra a API.
- Nenhum controle de editar/excluir em desktop nem mobile.
- O estado de erro foi **simulado no navegador** (requisições abortadas), não derrubando o backend.

## Verificação de segurança
- **Nenhuma ordem enviada / nenhuma corretora**: a API do Diário só tem GET e POST em `/journal/...`; PUT/DELETE retornam 405; guardas `test_no_order_or_broker_routes_exist` e `safety.test.ts` verdes; o código do Diário não importa rede, IA nem subprocessos.
- **Dados fictícios não aparecem como operação**: em modo `mock` o Diário mostra "indisponível"; no banco vazio não há indicadores; tudo que aparece foi digitado nesta homologação. O banner de `/diario` é "REGISTRO MANUAL E SIMULADO"; "SIMULADO" e "Contrato não homologado" aparecem no detalhe.
- **Isolamento**: Backtest, Quant, Risk, AI, guards e provedores **não importam o Diário**. O Diário importa apenas `app.backtest.costs` (regra de custos, leitura) e `app.risk.ClosedTrade` (ponte somente-leitura aprovada na 8.2), e usa o `Runner` só para ler configurações. Nada foi alterado nesses módulos.
- **Append-only**: ver cenário C (gatilhos no banco) e a suíte de integridade.

## Testes automatizados
**Na homologação original** (código `365b411`): backend 1245 passed, `ruff` e `mypy` limpos, `alembic check` sem operações pendentes; frontend com 93 testes Vitest e 6 E2E Playwright; verificador de API/banco 24/24.

**Resultado final** (branch em `811e29f`; backend e migrações inalterados desde a homologação):

| Verificação | Resultado |
|---|---|
| Backend (pytest, PostgreSQL de teste) | **1.245** passando |
| `ruff` | limpo |
| `mypy` | limpo (66 arquivos de `app/` na execução final) |
| `alembic check` | sem operações pendentes (resultado registrado na homologação; sem alteração de backend ou migrações depois) |
| Frontend `typecheck` / `lint` / Prettier | limpos |
| Vitest | **109** passando (13 arquivos) |
| Playwright E2E (API :8010 e PostgreSQL `investir_ia_test`, Vite :5183) | **20** passando |
| `build` | ok, com o aviso esperado de chunk acima de 500 kB (534 kB) |
| Verificador de API/banco da homologação | 24/24 (execução original) |

## Problemas encontrados

Descrição do que foi encontrado na homologação original; a coluna **Situação** registra o estado final.

| # | Gravidade | Descrição | Situação |
|---|---|---|---|
| F1 | **Média** (integridade de dados, defeito da 8.3) | Ao corrigir só o **preço de saída** de uma ENCERRADA, o formulário enviava também `exitReason` com o valor padrão do seletor (ALVO). Na homologação o motivo da operação A mudou de MANUAL para ALVO sem o usuário pedir. A trilha preservava o original, mas o dado efetivo ficava errado. | **Corrigido em `2d88697`** |
| F2 | Baixa | No mobile, as tabelas (painel/histórico) tinham 9 colunas; Entrada, Saída, Líquido e Registrada ficavam atrás de rolagem horizontal, e o líquido não era visível sem rolar. | **Corrigido em `cd1808d`** |
| F3 | Baixa | WebSocket 403 no E2E/homologação: configuração, não defeito do produto. | **Corrigido em `91e807a`** |
| F4 | Baixa (UX) | Após uma correção, o evento original continuava com botão "Corrigir" e sem marca de "corrigido"; os ids dos eventos não apareciam na trilha. | **Corrigido em `c0bd7d3`** |
| F5 | Informativa | Bundle de 534 kB (ver abaixo). | Registrado; otimização **não autorizada** |

Nenhum problema crítico ou alto. Nenhum defeito encontrado no domínio financeiro, no backend, na idempotência, na concorrência nem na trilha append-only.

## Correções posteriores (aprovadas)

Todas feitas no frontend e na configuração de testes. **Domínio financeiro, backend, migrações, Backtest, Quant, Risk e AI não foram alterados.**

- **F1 — `2d88697`**: a correção envia **somente os campos alterados** (preços comparados por valor decimal; motivo só se mudou). O seletor tem a opção "Manter atual (<motivo>)"; sem alteração, o formulário recusa o envio; o motivo da correção continua obrigatório. Testes: 8 de regressão Vitest (preço só, motivo só, ambos, entrada só, valor igual ao atual, motivo obrigatório, encerrar) e 2 E2E (corrigir só a saída mantém MANUAL; corrigir só a entrada não altera stop, alvo nem demais campos; eventos originais e cabeçalho idênticos antes/depois). Reintroduzir o comportamento antigo faz esses testes falharem.
- **F4 — `c0bd7d3`**: novo componente de trilha (`EventTrail`) que mostra o número `#id` de cada evento, a marca "Corrigido" no evento original, "Corrigido pelo evento #N — motivo: …" e, na correção, "Corrige o evento #N" com "antes → depois". Tudo derivado da resposta da API; originais permanecem visíveis e inalterados; "Corrigir novamente" só aparece quando a API permite. Testes: 5 Vitest e 1 E2E, com capturas `F4-trilha-antes.png` e `F4-trilha-depois.png`.
- **F2 — `cd1808d`**: abaixo de 768 px o histórico vira **cartões** (ativo, direção, contratos, estado, entrada/saída, líquido em uma linha, ações permitidas e "Ver detalhes e ações"); filtros e paginação preservados. Testes: 3 Vitest e 1 E2E em 390 px (sem tabela, sem rolagem horizontal da página nem de contêineres internos, líquido visível). Capturas `F2-historico-mobile-390.png` e `F2-detalhe-mobile-390.png`.
- **WebSocket (E2E) — `91e807a`**: o `playwright.config.ts` passa a definir `CORS_ORIGINS=http://127.0.0.1:5183` (origem exata, sem curinga) para a API de teste. O backend e a validação de `Origin` **não foram alterados nem enfraquecidos**. Novo `e2e/websocket.spec.ts`: a origem autorizada conecta, direto na API e pelo proxy do Vite, e o app mostra "Fluxo ao vivo (simulado)"; as origens não autorizadas continuam recebendo **403** (`http://evil.example`, `http://127.0.0.1:5173`, `http://localhost:5183`, `http://127.0.0.1:5184`, `https://127.0.0.1:5183` e `null`). Os casos negativos usam o WebSocket do Node com `Origin` explícito (o navegador não permite escolher esse cabeçalho) e foram validados por mutação: autorizando origens extras, eles falham.
- **Capturas — `811e29f`**: commit **somente de capturas** (PNGs em `docs/img-8-3/`, regravadas com o stream conectado e as correções F1/F2/F4 já presentes). Não contém correção funcional.

### Capturas finais (`docs/img-8-3/`)
`01-registro.png`, `02-detalhe.png`, `03-historico.png`, `04-estatisticas.png`, `05-semana.png`, `06-mobile.png`, `F2-historico-mobile-390.png`, `F2-detalhe-mobile-390.png`, `F4-trilha-antes.png`, `F4-trilha-depois.png`. As capturas da homologação original continuam em `docs/homologacao/img/` como evidência histórica.

## WebSocket 403 — resolvido (causa original, para registro)
- **Causa**: não era o proxy do Vite. O endpoint `/api/v1/ws/stream` valida o cabeçalho `Origin` contra `CORS_ORIGINS` (padrão: somente `http://localhost:5173` e `http://127.0.0.1:5173`) e fecha o handshake com 403 caso contrário. O E2E e a homologação serviam o app na porta **5183**, fora da lista.
- **Impacto original**: somente em portas não padrão (E2E/homologação): banner "Fluxo desconectado" e ruído no console. O Diário não usa WebSocket e nada foi afetado.
- **Resolução**: configuração do E2E em `91e807a` (acima). A verificação de origem do backend permaneceu intacta.

## Recomendação — bundle (não autorizada)
A otimização é uma melhoria independente, **ainda não autorizada** e não implementada. Um único chunk de 534 kB (168 kB gzip), pouco acima do limite do aviso; o custo real é moderado. Composição aproximada (por código-fonte): react-dom 44%, react-router 26%, lightweight-charts 13%, app 12%. Recomendação registrada (não implementada): (1) carregar as páginas por rota com `React.lazy` + `Suspense`, principalmente Gráficos (retira o lightweight-charts do carregamento inicial) e Diário; (2) `manualChunks` separando react/react-dom/react-router como vendor, para cache de longo prazo; (3) só depois ajustar `chunkSizeWarningLimit`. Ganho esperado: carregamento inicial perto de 60–70% do atual; medir com o mesmo `vite build` antes e depois.

## Limites desta homologação
- Chromium emulando mobile; **sem Safari e sem dispositivos físicos**.
- **Sem auditoria automatizada de acessibilidade.**
- **Sem teste de carga** e sem volume realista de histórico: a amostra de homologação tem **apenas 2 operações encerradas**.
- Custos usados são de teste e o **contrato segue "não homologado"**.
- **Bundle de 534 kB**: otimização registrada como melhoria independente, **não autorizada**.
- Dados simulados; o Diário é registro manual, sem corretora e sem envio de ordens.

## Integridade do ambiente
O banco de desenvolvimento (`investir_ia`) permaneceu **intocado** em toda a Etapa 8: 0 operações, 0 eventos e migração 0006, conferido antes e depois da homologação e novamente após a rodada de correções. Todos os testes destrutivos e E2E usaram exclusivamente `investir_ia_test`.

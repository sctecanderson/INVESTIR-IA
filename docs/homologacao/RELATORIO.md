# Homologação funcional do Diário de Operações

Branch `anderson/etapa-8-3-diario-ui` (HEAD de código `365b411`), árvore limpa antes da homologação. Ambiente: PostgreSQL 16 local, banco **`investir_ia_test`** (esvaziado pela via controlada, só em `*_test`), API em :8010, Vite em :5183, Chromium (Playwright) em desktop 1280×900 e mobile 390×844. Custos configurados para a homologação: corretagem R$ 0,50/contrato/lado, spread 1 ponto, derrapagem 1 tick. Banco de desenvolvimento: **intocado** (0 operações, 0 eventos, migração 0006 antes e depois).

Reprodução: `docs/homologacao/run.cjs` (interface) e `docs/homologacao/api_checks.py` (API, banco, cálculo independente). Evidências brutas: `evidence-ui.json`, `evidence-api.json`; capturas em `img/`.

## Resultado por cenário

| Cenário | Resultado |
|---|---|
| A — WIN compra com lucro | **Aprovado** |
| B — WDO venda com prejuízo | **Aprovado** |
| C — Auditoria (nota + correção) | **Aprovado com ressalva** (defeito F1) |
| D — Integridade (idempotência, conflito, concorrência) | **Aprovado** |
| E — Interface desktop/mobile | **Aprovado com ressalvas** (F2, F5) |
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
Backend: **1245 passed**, `ruff` limpo, `mypy` limpo (70 arquivos), `alembic check` sem operações pendentes. Frontend: `typecheck` e `lint` limpos, **93 testes Vitest** passando, `build` ok, **6 testes E2E Playwright** passando. Verificador de API/banco: **24/24**.

## Problemas encontrados

| # | Gravidade | Descrição | Recomendação |
|---|---|---|---|
| F1 | **Média** (integridade de dados, defeito da 8.3) | Ao corrigir só o **preço de saída** de uma ENCERRADA, o formulário envia também `exitReason` com o valor padrão do seletor (ALVO). Na homologação o motivo da operação A mudou de MANUAL para ALVO sem o usuário pedir, e isso entra na trilha e nas estatísticas por motivo. A trilha preserva o original, mas o dado efetivo fica errado. | Pré-selecionar o motivo atual ou oferecer "não alterar" e enviar **somente os campos alterados**; teste E2E cobrindo. Não mexe no domínio. |
| F2 | Baixa | No mobile, as tabelas (painel/histórico) têm 9 colunas; Entrada, Saída, Líquido e Registrada ficam atrás de rolagem horizontal dentro do cartão, e o líquido, informação principal, não é visível sem rolar. | Layout em cartões no mobile ou reduzir colunas. |
| F3 | Baixa | WebSocket 403 (ver abaixo): configuração, não defeito do produto. | Ajustar a config do E2E. |
| F4 | Baixa (UX) | Após uma correção, o evento original continua com botão "Corrigir" e sem marca de "corrigido"; a correção cita "evento #3", mas os ids não aparecem na trilha. | Marcar o evento corrigido e mostrar o número do evento. |
| F5 | Informativa | Bundle de 534 kB (ver abaixo). | Ver recomendação. |

Nenhum problema crítico ou alto. Nenhum defeito encontrado no domínio financeiro, no backend, na idempotência, na concorrência nem na trilha append-only.

## Pendência — WebSocket 403
- **Causa**: não é o proxy do Vite. O endpoint `/api/v1/ws/stream` valida o cabeçalho `Origin` contra `CORS_ORIGINS` (padrão: somente `http://localhost:5173` e `http://127.0.0.1:5173`) e fecha o handshake com 403 caso contrário. O E2E e a homologação servem o app na porta **5183**, fora da lista. Prova: direto na API e via proxy, `Origin: …:5173` conecta e `Origin: …:5183` recebe 403; com `CORS_ORIGINS=http://127.0.0.1:5183` a porta 5183 conecta e `http://evil.example` continua recusada.
- **Impacto**: somente nas execuções em porta não padrão (E2E/homologação): banner "Fluxo desconectado" e ruído no console. O Diário não usa WebSocket e nada foi afetado. No uso normal (porta 5173) conecta.
- **Correção recomendada**: no `playwright.config.ts`, definir `CORS_ORIGINS=http://127.0.0.1:5183` no ambiente da API de teste. **Não** relaxar a verificação de origem. Não alterei o stream nem a config.

## Recomendação — bundle
Um único chunk de 534 kB (168 kB gzip), pouco acima do limite do aviso; o custo real é moderado. Composição aproximada (por código-fonte): react-dom 44%, react-router 26%, lightweight-charts 13%, app 12%. Recomendo (não implementado): (1) carregar as páginas por rota com `React.lazy` + `Suspense`, principalmente Gráficos (retira o lightweight-charts do carregamento inicial) e Diário; (2) `manualChunks` separando react/react-dom/react-router como vendor, para cache de longo prazo; (3) só depois ajustar `chunkSizeWarningLimit`. Ganho esperado: carregamento inicial perto de 60–70% do atual; medir com o mesmo `vite build` antes e depois.

## Limites desta homologação
Chromium emulando mobile, sem dispositivo real nem Safari; sem auditoria automática de acessibilidade, sem teste de carga e sem volume realista de histórico (amostras pequenas: 2 encerradas). Custos usados são de teste e o contrato segue "não homologado".

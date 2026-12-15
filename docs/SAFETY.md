# Salvaguardas

1. Nenhum código de envio de ordens nem integração com corretora (teste `frontend/src/test/safety.test.ts`).
2. Todo dado carrega `source`, `mode` (SIMULATED/DELAYED/REALTIME), `quality` e `asOf`; a UI exibe selo por widget e banner permanente.
3. `backend/app/domain/provenance.py::may_generate_signal` bloqueia sinais com dado atrasado ou não verificado.
4. Score é "quantitativo"; nunca probabilidade enquanto `calibration != CALIBRADO`.
5. O LLM só lê sinais e produz texto; o motor quant não o importa (ver `docs/AI.md` e `backend/tests/test_ai_isolation.py`).
6. Segredos somente via variáveis de ambiente (`.env` fora do git).
7. Gate de sinais no backend (`app/guards/gate.py`): dado desatualizado, inválido, sem origem ou não verificado ⇒ nenhum sinal e registro em `signal_blocks`.
8. O WebSocket valida `Origin`; endpoints de controle do simulador só existem com `SIM_CONTROLS=true`.
9. IA (etapa 7): não cria, altera nem invalida sinais; não toca indicadores, parâmetros, Risk Engine nem ordens. Entrada imutável (pydantic `frozen`), saída barrada por política (probabilidade de lucro, garantia, ordem/recomendação). `ANTHROPIC_API_KEY` só no ambiente do servidor (fora do git, do frontend, de logs e respostas — `backend/tests/test_secrets.py`).

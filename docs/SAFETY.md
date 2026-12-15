# Salvaguardas

1. Nenhum código de envio de ordens nem integração com corretora (teste `frontend/src/test/safety.test.ts`).
2. Todo dado carrega `source`, `mode` (SIMULATED/DELAYED/REALTIME), `quality` e `asOf`; a UI exibe selo por widget e banner permanente.
3. `backend/app/domain/provenance.py::may_generate_signal` bloqueia sinais com dado atrasado ou não verificado.
4. Score é "quantitativo"; nunca probabilidade enquanto `calibration != CALIBRADO`.
5. O LLM (etapa 7) só lê sinais e produz texto; o motor quant não o importa.
6. Segredos somente via variáveis de ambiente (`.env` fora do git).

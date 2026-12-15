import { useState, type FormEvent } from 'react';
import { Card } from '@/components/ui/primitives';
import type { JournalApi } from '@/data/api/JournalApi';
import type { CreateBody, JournalDirection, JournalSymbol, WriteResult } from '@/domain/journal';
import { parseDecimalInput } from '@/lib/decimal';
import { ApiErrorBox, Field, btnCls, btnPrimaryCls, inputCls } from './ui';
import { useWrite } from './useWrite';

/** Registro manual de operação (PLANEJADA). Preços seguem como texto; a API valida as regras. */
export function OperationForm({
  api,
  onCreated,
  onCancel,
}: {
  api: JournalApi;
  onCreated: (r: WriteResult) => void;
  onCancel: () => void;
}) {
  const [symbol, setSymbol] = useState<JournalSymbol>('WIN');
  const [direction, setDirection] = useState<JournalDirection>('COMPRA');
  const [contracts, setContracts] = useState('1');
  const [entry, setEntry] = useState('');
  const [stop, setStop] = useState('');
  const [targets, setTargets] = useState('');
  const [signalId, setSignalId] = useState('');
  const [strategy, setStrategy] = useState('');
  const [note, setNote] = useState('');
  const [localErr, setLocalErr] = useState<string | null>(null);
  const w = useWrite(onCreated);

  function submit(e: FormEvent) {
    e.preventDefault();
    const body: CreateBody = { symbol, direction, contracts: Number(contracts) };
    if (!/^\d+$/.test(contracts.trim()))
      return setLocalErr('Contratos deve ser um número inteiro.');
    const prices: [string, string, 'plannedEntry' | 'plannedStop'][] = [
      [entry, 'Entrada planejada', 'plannedEntry'],
      [stop, 'Stop planejado', 'plannedStop'],
    ];
    for (const [raw, label, key] of prices) {
      if (!raw.trim()) continue;
      const p = parseDecimalInput(raw);
      if (p === null) return setLocalErr(`${label}: use número positivo com até 4 casas decimais.`);
      body[key] = p;
    }
    if (targets.trim()) {
      const parts = targets.split(/[;\s]+/).filter(Boolean);
      const parsed = parts.map(parseDecimalInput);
      if (parsed.some((p) => p === null))
        return setLocalErr('Alvos: separe por espaço ou ponto e vírgula; até 4 casas decimais.');
      body.plannedTargets = parsed as string[];
    }
    if (signalId.trim()) body.signalId = signalId.trim();
    if (strategy.trim()) body.strategyLabel = strategy.trim();
    if (note.trim()) body.setupNote = note.trim();
    setLocalErr(null);
    void w.run(JSON.stringify(body), (key) => api.create(body, key));
  }

  return (
    <Card
      title="Registrar operação"
      subtitle="Registro manual e simulado — nenhuma ordem é enviada."
    >
      <form
        onSubmit={submit}
        className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
        aria-label="Registrar operação"
      >
        <Field label="Ativo">
          <select
            className={inputCls}
            value={symbol}
            onChange={(e) => setSymbol(e.target.value as JournalSymbol)}
          >
            <option value="WIN">WIN (mini-índice)</option>
            <option value="WDO">WDO (mini-dólar)</option>
          </select>
        </Field>
        <Field label="Direção">
          <select
            className={inputCls}
            value={direction}
            onChange={(e) => setDirection(e.target.value as JournalDirection)}
          >
            <option value="COMPRA">COMPRA</option>
            <option value="VENDA">VENDA</option>
          </select>
        </Field>
        <Field label="Contratos">
          <input
            className={inputCls}
            inputMode="numeric"
            value={contracts}
            onChange={(e) => setContracts(e.target.value)}
          />
        </Field>
        <Field label="Entrada planejada (opcional)">
          <input
            className={inputCls}
            inputMode="decimal"
            value={entry}
            onChange={(e) => setEntry(e.target.value)}
          />
        </Field>
        <Field label="Stop planejado (opcional)">
          <input
            className={inputCls}
            inputMode="decimal"
            value={stop}
            onChange={(e) => setStop(e.target.value)}
          />
        </Field>
        <Field label="Alvos (opcional)" hint="Separe por espaço ou ;">
          <input
            className={inputCls}
            value={targets}
            onChange={(e) => setTargets(e.target.value)}
          />
        </Field>
        <Field label="Sinal de referência (opcional)" hint="Ex.: SIM-WIN-00001">
          <input
            className={inputCls}
            value={signalId}
            onChange={(e) => setSignalId(e.target.value)}
          />
        </Field>
        <Field label="Estratégia (opcional)">
          <input
            className={inputCls}
            value={strategy}
            onChange={(e) => setStrategy(e.target.value)}
          />
        </Field>
        <div className="sm:col-span-2 lg:col-span-4">
          <Field label="Nota do setup (opcional, até 500 caracteres)">
            <textarea
              className={inputCls}
              rows={2}
              maxLength={500}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </Field>
        </div>
        <div className="space-y-2 sm:col-span-2 lg:col-span-4">
          {localErr && (
            <p role="alert" className="text-xs text-[#FCA5A5]">
              {localErr}
            </p>
          )}
          <ApiErrorBox error={w.error} />
          <div className="flex gap-2">
            <button type="submit" className={btnPrimaryCls} disabled={w.busy}>
              {w.busy ? 'Registrando…' : 'Registrar operação'}
            </button>
            <button type="button" className={btnCls} onClick={onCancel} disabled={w.busy}>
              Fechar
            </button>
          </div>
        </div>
      </form>
    </Card>
  );
}

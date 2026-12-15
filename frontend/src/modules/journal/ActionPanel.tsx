import { useState, type FormEvent } from 'react';
import type { JournalApi } from '@/data/api/JournalApi';
import {
  EXIT_REASONS,
  type ExitReason,
  type JournalEvent,
  type Operation,
  type WriteResult,
} from '@/domain/journal';
import { decEq, fmtDecimal, parseDecimalInput } from '@/lib/decimal';
import { localToOffsetIso } from './labels';
import { ApiErrorBox, Field, btnCls, btnPrimaryCls, inputCls } from './ui';
import { useWrite } from './useWrite';

export type ActionKind = 'open' | 'close' | 'cancel' | 'note' | { correct: JournalEvent };

const PRICE_ERR = 'Informe um preço positivo com até 4 casas decimais.';

/**
 * Ações permitidas pela API (`allowedEvents`). Não há edição nem exclusão: correção = novo evento
 * com motivo; cancelar uma operação ABERTA = anulação. O estado final é sempre decidido pelo backend.
 */
export function ActionPanel({
  api,
  op,
  kind,
  onDone,
  onConflict,
  onClose,
}: {
  api: JournalApi;
  op: Operation;
  kind: ActionKind;
  onDone: (r: WriteResult) => void;
  onConflict: () => void;
  onClose: () => void;
}) {
  const id = op.header.publicId;
  const [price, setPrice] = useState('');
  // Encerrar exige um motivo (padrão ALVO). Em CORREÇÃO o padrão é '' = manter o atual: nada é enviado.
  const [reason, setReason] = useState<ExitReason | ''>(kind === 'close' ? 'ALVO' : '');
  const [text, setText] = useState('');
  const [localErr, setLocalErr] = useState<string | null>(null);
  const [when, setWhen] = useState('');
  const w = useWrite(onDone, onConflict);

  const correcting = typeof kind === 'object' ? kind.correct : null;
  const annul = kind === 'cancel' && op.state === 'ABERTA';

  function submit(e: FormEvent) {
    e.preventDefault();
    setLocalErr(null);
    const sig = (extra: unknown) =>
      JSON.stringify([id, typeof kind === 'string' ? kind : 'correct', extra]);
    if (kind === 'open' || kind === 'close') {
      const p = parseDecimalInput(price);
      if (p === null) return setLocalErr(PRICE_ERR);
      let occurredAt: string | undefined;
      if (when.trim()) {
        const iso = localToOffsetIso(when);
        if (iso === null) return setLocalErr('Data e hora inválidas.');
        occurredAt = iso;
      }
      if (kind === 'open') {
        const body = { entryPrice: p, ...(occurredAt && { occurredAt }) };
        return void w.run(sig(body), (k) => api.open(id, body, k));
      }
      if (!reason) return setLocalErr('Informe o motivo de saída.');
      const body = { exitPrice: p, exitReason: reason, ...(occurredAt && { occurredAt }) };
      return void w.run(sig(body), (k) => api.close(id, body, k));
    }
    if (kind === 'cancel') {
      if (!text.trim()) return setLocalErr('Informe o motivo.');
      const body = { reason: text.trim() };
      return void w.run(sig(body), (k) => api.cancel(id, body, k));
    }
    if (kind === 'note') {
      if (!text.trim()) return setLocalErr('Escreva a nota.');
      const body = { text: text.trim() };
      return void w.run(sig(body), (k) => api.note(id, body, k));
    }
    if (correcting) {
      if (!text.trim()) return setLocalErr('Informe o motivo da correção.');
      const body: Parameters<JournalApi['correct']>[1] = {
        eventId: correcting.id,
        reason: text.trim(),
      };
      // Só entram no corpo os campos que o usuário de fato quer ALTERAR (diferentes do valor vigente).
      if (correcting.type === 'ABERTA') {
        const p = parseDecimalInput(price);
        if (p === null) return setLocalErr(PRICE_ERR);
        if (!decEq(p, op.entryPrice)) body.entryPrice = p;
      } else {
        if (price.trim()) {
          const p = parseDecimalInput(price);
          if (p === null) return setLocalErr(PRICE_ERR);
          if (!decEq(p, op.exitPrice)) body.exitPrice = p;
        }
        if (reason && reason !== op.exitReason) body.exitReason = reason;
      }
      if (
        body.entryPrice === undefined &&
        body.exitPrice === undefined &&
        body.exitReason === undefined
      ) {
        return setLocalErr('Altere ao menos um campo: o valor informado é igual ao atual.');
      }
      return void w.run(sig(body), (k) => api.correct(id, body, k));
    }
  }

  const title =
    kind === 'open'
      ? 'Abrir operação'
      : kind === 'close'
        ? 'Encerrar operação'
        : kind === 'cancel'
          ? annul
            ? 'Anular operação (lançamento indevido)'
            : 'Cancelar operação'
          : kind === 'note'
            ? 'Anotar'
            : `Corrigir evento ${correcting?.type === 'ABERTA' ? 'de abertura' : 'de encerramento'}`;

  const needsPrice = kind === 'open' || kind === 'close' || !!correcting;
  const needsReason = kind === 'close' || correcting?.type === 'ENCERRADA';
  const needsText = kind === 'cancel' || kind === 'note' || !!correcting;

  return (
    <form
      onSubmit={submit}
      aria-label={title}
      className="space-y-3 rounded border border-primary/40 bg-elevated/60 p-3"
    >
      <h3 className="text-sm font-semibold">{title}</h3>
      {annul && (
        <p className="text-xs text-subtle">
          A operação sairá das estatísticas. O histórico é preservado na trilha de eventos.
        </p>
      )}
      {correcting && (
        <p className="text-xs text-subtle">
          O evento original permanece intacto; a correção é registrada como novo evento com motivo.
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {needsPrice && (
          <Field
            label={
              kind === 'open' || correcting?.type === 'ABERTA'
                ? 'Preço de entrada'
                : correcting
                  ? `Novo preço de saída (opcional; atual ${fmtDecimal(op.exitPrice, { min: 0 })})`
                  : 'Preço de saída'
            }
          >
            <input
              className={inputCls}
              inputMode="decimal"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
            />
          </Field>
        )}
        {(kind === 'open' || kind === 'close') && (
          <Field
            label={`Ocorreu em (opcional) — ${kind === 'open' ? 'abertura' : 'encerramento'}`}
            hint="Horário de Brasília (UTC-3). Em branco = agora."
          >
            <input
              type="datetime-local"
              step="1"
              className={inputCls}
              value={when}
              onChange={(e) => setWhen(e.target.value)}
            />
          </Field>
        )}
        {needsReason && (
          <Field label="Motivo de saída">
            <select
              className={inputCls}
              value={reason}
              onChange={(e) => setReason(e.target.value as ExitReason | '')}
            >
              {correcting && <option value="">Manter atual ({op.exitReason ?? '—'})</option>}
              {EXIT_REASONS.map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
          </Field>
        )}
        {needsText && (
          <div className="sm:col-span-2">
            <Field
              label={
                kind === 'note'
                  ? 'Nota (até 500 caracteres)'
                  : 'Motivo (obrigatório, até 500 caracteres)'
              }
            >
              <textarea
                className={inputCls}
                rows={2}
                maxLength={500}
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            </Field>
          </div>
        )}
      </div>
      {localErr && (
        <p role="alert" className="text-xs text-[#FCA5A5]">
          {localErr}
        </p>
      )}
      <ApiErrorBox error={w.error} />
      <div className="flex gap-2">
        <button type="submit" className={btnPrimaryCls} disabled={w.busy}>
          {w.busy ? 'Enviando…' : 'Confirmar'}
        </button>
        <button type="button" className={btnCls} onClick={onClose} disabled={w.busy}>
          Voltar
        </button>
      </div>
    </form>
  );
}

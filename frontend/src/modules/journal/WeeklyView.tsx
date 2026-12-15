import { useState } from 'react';
import { AsyncView } from '@/components/ui/AsyncView';
import { Card } from '@/components/ui/primitives';
import type { JournalApi } from '@/data/api/JournalApi';
import { useAsync } from '@/data/useAsync';
import { fmtDecimal } from '@/lib/decimal';
import { StatsGrid } from './StatsView';
import { Field, Money, btnCls, inputCls } from './ui';

const WEEK = /^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$/;

/** Resumo semanal produzido pela API (texto, padrões e comparação com a semana anterior). */
export function WeeklyView({ api, version }: { api: JournalApi; version: number }) {
  const [week, setWeek] = useState('');
  const [applied, setApplied] = useState('');
  const bad = week.trim() !== '' && !WEEK.test(week.trim().toUpperCase());
  const res = useAsync(() => api.weeklyDigest(applied || undefined), [api, applied], [version]);
  return (
    <Card
      title="Resumo semanal"
      action={
        <form
          className="flex items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!bad) setApplied(week.trim().toUpperCase());
          }}
        >
          <Field label="Semana (ex.: 2026-W50)">
            <input
              className={inputCls}
              value={week}
              onChange={(e) => setWeek(e.target.value)}
              placeholder="semana atual"
            />
          </Field>
          <button type="submit" className={btnCls} disabled={bad}>
            Ver semana
          </button>
        </form>
      }
    >
      {bad && (
        <p role="alert" className="mb-2 text-xs text-[#FCA5A5]">
          Formato esperado: AAAA-Wss (ex.: 2026-W50).
        </p>
      )}
      <AsyncView state={res} onRetry={res.reload} lines={5}>
        {(d) => (
          <div className="space-y-4">
            <p className="text-sm">
              <strong>{d.week}</strong>{' '}
              <span className="text-subtle">
                ({d.start.slice(0, 10)} a {d.end.slice(0, 10)})
              </span>
              {d.previousStats.n > 0 && (
                <span className="ml-3 text-xs text-subtle">
                  vs. semana anterior: <Money value={d.netDelta} />
                </span>
              )}
            </p>
            {d.stats.n === 0 && d.openAtWeekEnd === 0 && (
              <p className="text-sm text-subtle">Nenhuma operação encerrada nesta semana.</p>
            )}
            <StatsGrid s={d.stats} />
            {d.daily.length > 0 && (
              <ul className="grid gap-2 sm:grid-cols-5" aria-label="Resultado por dia">
                {d.daily.map((day) => (
                  <li
                    key={day.date}
                    className="rounded border border-line bg-elevated/50 p-2 text-xs"
                  >
                    <div className="text-subtle">{day.date}</div>
                    <div className="num">{day.n} op.</div>
                    <Money value={day.net} />
                  </li>
                ))}
              </ul>
            )}
            {d.summaryLines.length > 0 && (
              <ul className="list-disc space-y-1 pl-5 text-sm">
                {d.summaryLines.map((l, i) => (
                  <li key={i}>{l}</li>
                ))}
              </ul>
            )}
            <p className="text-xs text-subtle">
              Em aberto ao fim da semana: {d.openAtWeekEnd} · anuladas: {d.annulledInWeek} ·
              canceladas: {d.cancelledInWeek} · correções: {d.correctionsInWeek}
              {d.bestTrade && (
                <>
                  {' '}
                  · melhor: {d.bestTrade.id} (R$ {fmtDecimal(d.bestTrade.net)})
                </>
              )}
              {d.worstTrade && (
                <>
                  {' '}
                  · pior: {d.worstTrade.id} (R$ {fmtDecimal(d.worstTrade.net)})
                </>
              )}
            </p>
            {d.patterns.length > 0 && (
              <section aria-label="Padrões observados">
                <h3 className="mb-1 text-sm font-semibold">Padrões observados</h3>
                <ul className="space-y-1 text-sm">
                  {d.patterns.map((p) => (
                    <li key={p.code}>
                      {p.text}
                      {p.detail && <span className="text-xs text-subtle"> — {p.detail}</span>}
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {d.patternsSuppressed && (
              <p className="text-xs text-subtle">Padrões omitidos: amostra insuficiente.</p>
            )}
            <p className="text-[11px] text-muted">{d.disclaimer}</p>
          </div>
        )}
      </AsyncView>
    </Card>
  );
}

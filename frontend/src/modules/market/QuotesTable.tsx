import { Badge, Change } from '@/components/ui/primitives';
import type { Quote } from '@/domain/types';
import { fmtCompact, fmtNum, fmtPct } from '@/lib/format';

/** Tabela no desktop/tablet; lista de cartões no celular. */
export function QuotesTable({ quotes, compact = false }: { quotes: Quote[]; compact?: boolean }) {
  const row = (q: Quote) => {
    const chg = ((q.last - q.prevClose) / q.prevClose) * 100;
    return { q, chg };
  };
  const rows = quotes.map(row);
  return (
    <>
      <div className="hidden md:block">
        <table className="w-full text-sm">
          <caption className="sr-only">Ativos acompanhados (dados simulados)</caption>
          <thead>
            <tr className="border-b border-line text-left text-xs text-subtle">
              <th scope="col" className="py-2 pr-3 font-medium">
                Ativo
              </th>
              <th scope="col" className="py-2 pr-3 text-right font-medium">
                Último
              </th>
              <th scope="col" className="py-2 pr-3 text-right font-medium">
                Var.
              </th>
              {!compact && (
                <>
                  <th scope="col" className="py-2 pr-3 text-right font-medium">
                    Máxima
                  </th>
                  <th scope="col" className="py-2 pr-3 text-right font-medium">
                    Mínima
                  </th>
                  <th scope="col" className="py-2 text-right font-medium">
                    Volume
                  </th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ q, chg }) => (
              <tr key={q.symbol} className="border-b border-line/60 last:border-0">
                <th scope="row" className="py-2 pr-3 text-left font-normal">
                  <span className="font-semibold">{q.symbol}</span>{' '}
                  {q.priority && <Badge tone="primary">Prioritário</Badge>}
                  <div className="text-xs text-subtle">{q.name}</div>
                </th>
                <td className="num py-2 pr-3 text-right">{fmtNum(q.last, q.decimals)}</td>
                <td className="py-2 pr-3 text-right">
                  <Change value={chg} text={fmtPct(chg)} />
                </td>
                {!compact && (
                  <>
                    <td className="num py-2 pr-3 text-right">{fmtNum(q.high, q.decimals)}</td>
                    <td className="num py-2 pr-3 text-right">{fmtNum(q.low, q.decimals)}</td>
                    <td className="num py-2 text-right">
                      {q.volume === null ? '—' : fmtCompact(q.volume)}
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul
        className="divide-y divide-line md:hidden"
        aria-label="Ativos acompanhados (dados simulados)"
      >
        {rows.map(({ q, chg }) => (
          <li key={q.symbol} className="flex items-center justify-between gap-3 py-3">
            <div>
              <div className="font-semibold">
                {q.symbol} {q.priority && <Badge tone="primary">Prioritário</Badge>}
              </div>
              <div className="text-xs text-subtle">{q.name}</div>
              <div className="num mt-1 text-[11px] text-subtle">
                Máx {fmtNum(q.high, q.decimals)} · Mín {fmtNum(q.low, q.decimals)}
              </div>
            </div>
            <div className="text-right">
              <div className="num text-base">{fmtNum(q.last, q.decimals)}</div>
              <Change value={chg} text={fmtPct(chg)} />
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

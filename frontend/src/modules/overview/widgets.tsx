import { AsyncView } from '@/components/ui/AsyncView';
import { Badge, Card, Change } from '@/components/ui/primitives';
import { useDataProvider } from '@/data';
import { useLive } from '@/data/live';
import { useAsync } from '@/data/useAsync';
import { StatusBadge } from '@/components/signals/SignalCard';
import { REGIME_LABEL, fmtDateTime, fmtNum, fmtPct } from '@/lib/format';
import { INSTRUMENTS } from '@/data/mock/instruments';
import { Link } from 'react-router-dom';

export function IndicatorsStrip() {
  const provider = useDataProvider();
  const s = useAsync(() => provider.getMarketIndicators(), [provider]);
  return (
    <AsyncView
      state={s}
      onRetry={s.reload}
      lines={2}
      emptyTitle="Sem indicadores"
      isEmpty={(d) => d.data.length === 0}
    >
      {(env) => (
        <ul
          aria-label="Indicadores de mercado (simulados)"
          className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8"
        >
          {env.data.map((i) => (
            <li key={i.id} className="rounded-lg border border-line bg-surface px-3 py-2">
              <div className="text-xs text-subtle">{i.label}</div>
              <div className="num text-base font-medium">
                {fmtNum(i.value, i.decimals)}
                {i.suffix && <span className="ml-1 text-[11px] text-subtle">{i.suffix}</span>}
              </div>
              <Change value={i.changePct} text={fmtPct(i.changePct)} />
            </li>
          ))}
        </ul>
      )}
    </AsyncView>
  );
}

export function ConditionsCard() {
  const provider = useDataProvider();
  const s = useAsync(() => provider.getMarketConditions(), [provider]);
  return (
    <Card
      title="Condições gerais"
      subtitle="Regime classificado pelo motor quantitativo"
      meta={s.status === 'ready' ? s.data.meta : undefined}
    >
      <AsyncView state={s} onRetry={s.reload} lines={4} isEmpty={(d) => d.data.length === 0}>
        {(env) => (
          <ul className="space-y-3">
            {env.data.map((c) => (
              <li key={c.symbol} className="rounded border border-line bg-elevated p-3">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">{c.symbol}</span>
                  <Badge
                    tone={
                      c.regime === 'ALTA_VOLATILIDADE'
                        ? 'warn'
                        : c.regime === 'TENDENCIA'
                          ? 'primary'
                          : 'neutral'
                    }
                  >
                    {REGIME_LABEL[c.regime]}
                  </Badge>
                </div>
                <dl className="mt-2 grid grid-cols-3 gap-2 text-xs">
                  <div>
                    <dt className="text-subtle">ATR (14)</dt>
                    <dd className="num">
                      {c.atr === null ? '—' : fmtNum(c.atr, INSTRUMENTS[c.symbol].decimals)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-subtle">Vol. rel.</dt>
                    <dd className="num">
                      {c.volatilityRatio === null ? '—' : `${fmtNum(c.volatilityRatio, 2)}×`}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-subtle">Volume/média</dt>
                    <dd className="num">
                      {c.volumeVsAvg === null ? '—' : `${fmtNum(c.volumeVsAvg, 2)}×`}
                    </dd>
                  </div>
                </dl>
              </li>
            ))}
          </ul>
        )}
      </AsyncView>
    </Card>
  );
}

export function RadarPreview() {
  const provider = useDataProvider();
  const { signalVersion } = useLive();
  const s = useAsync(() => provider.getSignals(), [provider], [signalVersion]);
  return (
    <Card
      title="Radar de oportunidades"
      meta={s.status === 'ready' ? s.data.meta : undefined}
      action={
        <Link to="/radar" className="text-xs text-primary hover:underline">
          Ver radar
        </Link>
      }
    >
      <AsyncView
        state={s}
        onRetry={s.reload}
        lines={4}
        isEmpty={(d) => d.data.length === 0}
        emptyTitle="Nenhum sinal ativo"
        emptyHint="O motor não gerou setups no momento."
      >
        {(env) => (
          <ul className="divide-y divide-line">
            {env.data.slice(0, 4).map((g) => (
              <li key={g.id} className="flex items-center justify-between gap-2 py-2">
                <div>
                  <span className="font-semibold">{g.symbol}</span>{' '}
                  <span className="text-xs text-subtle">{g.direction}</span>
                  <div className="text-xs text-subtle">{g.strategy}</div>
                </div>
                <div className="text-right">
                  <StatusBadge status={g.status} />
                  <div className="num mt-0.5 text-[11px] text-subtle">score {g.score}/100</div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </AsyncView>
    </Card>
  );
}

const IMPACT_TONE = { ALTO: 'danger', MEDIO: 'warn', BAIXO: 'neutral' } as const;

export function NewsCard() {
  const provider = useDataProvider();
  const s = useAsync(() => provider.getNews(), [provider]);
  return (
    <Card title="Notícias relevantes" meta={s.status === 'ready' ? s.data.meta : undefined}>
      <AsyncView
        state={s}
        onRetry={s.reload}
        isEmpty={(d) => d.data.length === 0}
        emptyTitle="Sem notícias"
      >
        {(env) => (
          <ul className="divide-y divide-line">
            {env.data.map((n) => (
              <li key={n.id} className="py-2">
                <div className="flex items-start justify-between gap-2">
                  <p className="text-sm">{n.title}</p>
                  <Badge tone={IMPACT_TONE[n.impact]}>Impacto {n.impact.toLowerCase()}</Badge>
                </div>
                <p className="mt-0.5 text-xs text-subtle">{n.summary}</p>
                <p className="mt-0.5 text-[11px] text-subtle">
                  {n.source} · {fmtDateTime(n.publishedAt)} · {n.tags.join(', ')}
                </p>
              </li>
            ))}
          </ul>
        )}
      </AsyncView>
    </Card>
  );
}

export function CalendarCard() {
  const provider = useDataProvider();
  const s = useAsync(() => provider.getCalendar(), [provider]);
  return (
    <Card title="Calendário econômico" meta={s.status === 'ready' ? s.data.meta : undefined}>
      <AsyncView
        state={s}
        onRetry={s.reload}
        isEmpty={(d) => d.data.length === 0}
        emptyTitle="Sem eventos"
      >
        {(env) => (
          <ul className="divide-y divide-line">
            {env.data.map((e) => (
              <li key={e.id} className="flex items-center justify-between gap-2 py-2">
                <div>
                  <p className="text-sm">{e.title}</p>
                  <p className="num text-[11px] text-subtle">
                    {fmtDateTime(e.at)} · {e.country}
                    {e.forecast ? ` · prev. ${e.forecast}` : ''}
                  </p>
                </div>
                <Badge tone={IMPACT_TONE[e.impact]}>{e.impact}</Badge>
              </li>
            ))}
          </ul>
        )}
      </AsyncView>
    </Card>
  );
}

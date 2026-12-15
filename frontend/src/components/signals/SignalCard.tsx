import { ArrowDownRight, ArrowUpRight, Eye, Hourglass, ShieldOff } from 'lucide-react';
import { AiExplanation } from '@/components/signals/AiExplanation';
import { Badge, cx } from '@/components/ui/primitives';
import type { Signal, SignalStatus } from '@/domain/types';
import { INSTRUMENTS } from '@/data/mock/instruments';
import { REGIME_LABEL, fmtDateTime, fmtNum } from '@/lib/format';

export const STATUS_META: Record<
  SignalStatus,
  { label: string; tone: 'success' | 'danger' | 'primary' | 'neutral' | 'warn'; icon: typeof Eye }
> = {
  WATCHING: { label: 'WATCHING · Em observação', tone: 'primary', icon: Eye },
  BUY: { label: 'BUY · Compra', tone: 'success', icon: ArrowUpRight },
  SELL: { label: 'SELL · Venda', tone: 'danger', icon: ArrowDownRight },
  INVALIDATED: { label: 'INVALIDATED · Invalidado', tone: 'warn', icon: ShieldOff },
  EXPIRED: { label: 'EXPIRED · Expirado', tone: 'neutral', icon: Hourglass },
};

export function StatusBadge({ status }: { status: SignalStatus }) {
  const m = STATUS_META[status];
  const Icon = m.icon;
  return (
    <Badge tone={m.tone}>
      <Icon className="h-3 w-3" aria-hidden />
      {m.label}
    </Badge>
  );
}

export function ScoreMeter({ score, calibrated }: { score: number; calibrated: boolean }) {
  return (
    <div
      className="min-w-[8rem]"
      title="Score quantitativo do motor. Não representa probabilidade de lucro."
    >
      <div className="flex items-baseline justify-between text-xs">
        <span className="text-subtle">Score quantitativo</span>
        <span className="num font-medium">
          {score}
          <span className="text-subtle">/100</span>
        </span>
      </div>
      <div
        role="meter"
        aria-label="Score quantitativo"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={score}
        className="mt-1 h-1.5 overflow-hidden rounded bg-elevated"
      >
        <div className="h-full bg-ai" style={{ width: `${score}%` }} />
      </div>
      {!calibrated && (
        <p className="mt-1 text-[11px] text-[#FBBF24]">Não calibrado — não é probabilidade</p>
      )}
    </div>
  );
}

function Level({
  label,
  value,
  decimals,
  tone,
}: {
  label: string;
  value: number;
  decimals: number;
  tone?: 'danger' | 'success';
}) {
  return (
    <div>
      <dt className="text-[11px] text-subtle">{label}</dt>
      <dd
        className={cx(
          'num text-sm',
          tone === 'danger' && 'text-[#F87171]',
          tone === 'success' && 'text-[#4ADE80]',
        )}
      >
        {fmtNum(value, decimals)}
      </dd>
    </div>
  );
}

export function SignalCard({ signal }: { signal: Signal }) {
  const d = INSTRUMENTS[signal.symbol].decimals;
  const dirTone =
    signal.direction === 'COMPRA'
      ? 'text-[#4ADE80]'
      : signal.direction === 'VENDA'
        ? 'text-[#F87171]'
        : 'text-subtle';
  return (
    <article
      aria-label={`Sinal ${signal.id}`}
      className="rounded-lg border border-line bg-surface p-4"
    >
      <header className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-base font-semibold">{signal.symbol}</h3>
            <span className={cx('text-sm font-medium', dirTone)}>{signal.direction}</span>
            <Badge tone="warn">SIMULADO</Badge>
          </div>
          <p className="text-xs text-subtle">
            {signal.strategy} · {fmtDateTime(signal.timestamp)}
          </p>
        </div>
        <StatusBadge status={signal.status} />
      </header>

      <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Level label="Preço de referência" value={signal.referencePrice} decimals={d} />
        <Level label="Stop técnico" value={signal.stop} decimals={d} tone="danger" />
        <Level label="Alvo 1" value={signal.targets[0] ?? 0} decimals={d} tone="success" />
        <Level label="Alvo 2" value={signal.targets[1] ?? 0} decimals={d} tone="success" />
      </dl>
      {signal.direction === 'NEUTRO' && (
        <p className="mt-2 text-[11px] text-subtle">
          Níveis condicionais: valem somente se um gatilho for confirmado.
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="text-[11px] text-subtle">Risco/retorno (alvo 1)</div>
          <div className="num text-sm">1 : {fmtNum(signal.riskReward, 2)}</div>
        </div>
        <div>
          <div className="text-[11px] text-subtle">Regime</div>
          <div className="text-sm">{REGIME_LABEL[signal.regime]}</div>
        </div>
        <ScoreMeter score={signal.score} calibrated={signal.calibration === 'CALIBRADO'} />
      </div>

      <details className="mt-3 border-t border-line pt-3 text-sm">
        <summary className="cursor-pointer text-xs font-medium text-primary">
          Condições, fonte e versões
        </summary>
        <div className="mt-3 grid gap-4 md:grid-cols-2">
          <div>
            <h4 className="mb-1 text-xs font-semibold text-subtle">Confirmação</h4>
            <ul className="list-disc space-y-1 pl-4 text-xs">
              {signal.confirmation.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          </div>
          <div>
            <h4 className="mb-1 text-xs font-semibold text-subtle">Invalidação</h4>
            <ul className="list-disc space-y-1 pl-4 text-xs">
              {signal.invalidation.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          </div>
        </div>
        <dl className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
          <div>
            <dt className="text-subtle">Fonte</dt>
            <dd>{signal.data.source}</dd>
          </div>
          <div>
            <dt className="text-subtle">Qualidade</dt>
            <dd>
              {signal.data.quality} · {signal.data.mode}
            </dd>
          </div>
          <div>
            <dt className="text-subtle">Estratégia</dt>
            <dd className="num">v{signal.strategyVersion}</dd>
          </div>
          <div>
            <dt className="text-subtle">Modelo</dt>
            <dd className="num">{signal.modelVersion}</dd>
          </div>
        </dl>
      </details>

      <AiExplanation signalId={signal.id} />
    </article>
  );
}

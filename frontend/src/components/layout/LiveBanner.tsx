import { ShieldAlert, Wifi, WifiOff } from 'lucide-react';
import { useLive } from '@/data/live';

const LABEL = {
  off: '',
  connecting: 'Conectando ao fluxo…',
  open: 'Fluxo ao vivo (simulado)',
  closed: 'Fluxo desconectado — reconectando',
};

/** Mostra estado da conexão e, quando o gate bloqueia sinais, o motivo (dados desatualizados/inválidos). */
export function LiveBanner() {
  const { status, gate } = useLive();
  if (status === 'off') return null;
  const blocked = (gate ?? []).filter((g) => !g.signalsAllowed);
  return (
    <div aria-live="polite">
      <div className="flex items-center justify-end gap-1.5 border-b border-line bg-surface px-3 py-1 text-[11px] text-subtle">
        {status === 'open' ? (
          <Wifi className="h-3 w-3 text-[#4ADE80]" aria-hidden />
        ) : (
          <WifiOff className="h-3 w-3 text-warn" aria-hidden />
        )}
        <span>{LABEL[status]}</span>
      </div>
      {blocked.length > 0 && (
        <div
          role="alert"
          className="flex items-start gap-2 border-b border-danger/40 bg-danger/10 px-3 py-2 text-xs text-[#F87171]"
        >
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span>
            <strong>Geração de sinais bloqueada.</strong>{' '}
            {blocked
              .map((b) => `${b.symbol}: ${b.reasons.map((r) => r.message).join('; ')}`)
              .join(' · ')}
          </span>
        </div>
      )}
    </div>
  );
}

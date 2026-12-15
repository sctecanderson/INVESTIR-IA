import { Sparkles } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Badge } from '@/components/ui/primitives';
import { useDataProvider } from '@/data';
import type { SignalAnalysis, SignalExplanation } from '@/domain/types';
import { fmtDateTime } from '@/lib/format';

const SUFFICIENCY: Record<SignalExplanation['sufficiency'], string> = {
  SUFICIENTE: 'Contexto suficiente',
  PARCIAL: 'Contexto parcial',
  INSUFICIENTE: 'Contexto insuficiente',
};

function Section({ title, items, note }: { title: string; items: string[]; note?: string }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h5 className="mb-1 text-xs font-semibold text-subtle">{title}</h5>
      {note && <p className="mb-1 text-[11px] text-subtle">{note}</p>}
      <ul className="list-disc space-y-1 pl-4 text-xs">
        {items.map((t) => (
          <li key={t}>{t}</li>
        ))}
      </ul>
    </div>
  );
}

function Body({ a }: { a: SignalAnalysis }) {
  const e = a.explanation;
  if (!e) {
    return (
      <p role="alert" className="text-xs text-[#FBBF24]">
        {a.error ?? 'Explicação indisponível.'} O motor quantitativo continua operando normalmente.
      </p>
    );
  }
  return (
    <div className="space-y-3">
      <p className="text-sm">{e.summary}</p>
      <p className="text-xs text-subtle">
        <b>Contexto:</b> {e.context} <b>Tendência:</b> {e.trend}
      </p>
      <div className="grid gap-4 md:grid-cols-2">
        <Section title="Por que foi gerado" items={e.whyGenerated} />
        <Section title="Fatores que sustentam" items={e.supportingFactors} />
        <Section title="Fatos disponíveis" items={e.facts} />
        <Section title="Interpretações (não são fatos)" items={e.interpretations} />
        <Section title="Indicadores" items={e.indicators} />
        <Section title="Riscos a observar" items={e.risks} />
        <Section title="O que pode invalidar" items={e.invalidation} />
        <Section
          title="Informações ausentes"
          items={e.missingInformation}
          note="Lista definida pelo servidor, não pela IA."
        />
      </div>
    </div>
  );
}

export function AiExplanation({ signalId }: { signalId: string }) {
  const provider = useDataProvider();
  const [analysis, setAnalysis] = useState<SignalAnalysis | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    provider
      .getSignalAnalysis(signalId)
      .then((a) => alive && setAnalysis(a))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [provider, signalId]);

  const request = useCallback(
    async (refresh: boolean) => {
      setLoading(true);
      setError(null);
      try {
        setAnalysis(await provider.requestSignalAnalysis(signalId, refresh));
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Falha ao consultar a IA.');
      } finally {
        setLoading(false);
      }
    },
    [provider, signalId],
  );

  return (
    <section aria-label="Explicação por IA" className="mt-3 border-t border-line pt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="flex items-center gap-1.5 text-xs font-semibold text-ai">
          <Sparkles className="h-3.5 w-3.5" aria-hidden /> Explicação por IA
        </h4>
        <button
          type="button"
          disabled={loading}
          onClick={() => void request(analysis !== null)}
          className="rounded border border-line px-2 py-1 text-xs hover:bg-elevated disabled:opacity-50"
        >
          {loading ? 'Consultando IA…' : analysis ? 'Atualizar explicação' : 'Explicar com IA'}
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-xs text-[#FBBF24]">
          {error} O motor quantitativo continua operando normalmente.
        </p>
      )}
      {analysis && (
        <div className="mt-2 space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-subtle">
            <Badge tone="neutral">IA</Badge>
            <span>{analysis.provider}</span>
            <span className="num">· {analysis.servedModel ?? analysis.model}</span>
            <span>· prompt {analysis.promptVersion}</span>
            <span>· {fmtDateTime(analysis.requestedAt)}</span>
            {analysis.explanation && <span>· {SUFFICIENCY[analysis.explanation.sufficiency]}</span>}
            {analysis.cached && <span>· reaproveitada</span>}
          </div>
          <Body a={analysis} />
          {analysis.warnings.length > 0 && (
            <p className="text-[11px] text-[#FBBF24]">
              Avisos de verificação: {analysis.warnings.join(', ')}
            </p>
          )}
          <p className="text-[11px] text-subtle">{analysis.disclaimer}</p>
        </div>
      )}
    </section>
  );
}

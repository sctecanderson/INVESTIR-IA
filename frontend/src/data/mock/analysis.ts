import type { SignalAnalysis } from '@/domain/types';

/** Explicação fictícia e determinística (modo demonstração: NENHUMA chamada à IA é feita). */
export function mockAnalysis(signalId: string): SignalAnalysis {
  return {
    id: null,
    signalId,
    status: 'OK',
    provider: 'anthropic',
    model: 'demonstração (sem IA)',
    servedModel: null,
    promptVersion: 'mock',
    requestedAt: '2026-12-09T12:45:00-03:00',
    dataAsOf: null,
    explanation: {
      sufficiency: 'PARCIAL',
      summary:
        'Texto de demonstração: no modo real a explicação vem da IA, a partir dos dados do motor.',
      context: 'Regime informado pelo motor quantitativo; contexto externo não avaliado.',
      trend: 'Descrição de tendência a partir de EMA 9 e EMA 21 fornecidas pelo motor.',
      whyGenerated: ['O motor aplicou a regra da estratégia sobre dados simulados.'],
      supportingFactors: ['Volume relativo acima da média recente (dado do motor).'],
      indicators: ['RSI 14 e ATR 14 calculados pelo motor.'],
      risks: ['Dados simulados; sem notícias nem calendário econômico.'],
      invalidation: ['As condições de invalidação do sinal listadas acima.'],
      facts: ['O sinal foi emitido pelo motor com score não calibrado.'],
      interpretations: ['A leitura do contexto é uma interpretação, não um fato.'],
      missingInformation: [
        'Notícias e comunicados',
        'Calendário econômico e eventos macro',
        'Livro de ofertas e fluxo de ordens',
        'Correlação com outros ativos',
        'Dados reais de mercado (a fonte é simulada)',
      ],
    },
    warnings: [],
    error: null,
    usage: { inputTokens: 0, outputTokens: 0, costUsd: 0 },
    latencyMs: 0,
    cached: false,
    disclaimer:
      'Explicação gerada por IA a partir dos dados do motor quantitativo. Não altera o sinal, não é probabilidade de lucro e não é recomendação.',
  };
}

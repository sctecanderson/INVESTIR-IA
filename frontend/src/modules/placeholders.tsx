import { ModulePlaceholder } from './Placeholder';

export const MacroPage = () => (
  <ModulePlaceholder
    title="Macro"
    description="Inteligência macroeconômica."
    planned={[
      'Agenda e surpresas de indicadores',
      'Contexto de juros, câmbio e commodities',
      'Resumo contextual por IA (somente leitura)',
    ]}
  />
);
export const RiskPage = () => (
  <ModulePlaceholder
    title="Centro de Risco"
    description="Gestão de risco e disciplina operacional."
    planned={[
      'Dimensionamento por contrato (WIN R$ 0,20/pt · WDO R$ 10/pt)',
      'Limite de perda diária e circuit breaker',
      'Checklist pré-operação com validação humana',
    ]}
  />
);
export const BacktestingPage = () => (
  <ModulePlaceholder
    title="Backtesting"
    description="Validação histórica de estratégias."
    planned={[
      'Custos, spread e slippage por contrato',
      'Validação temporal walk-forward com embargo',
      'Relatório de robustez e tamanho de amostra',
    ]}
  />
);
export const JournalPage = () => (
  <ModulePlaceholder
    title="Diário de Operações"
    description="Registro e revisão manual."
    planned={[
      'Registro manual de operações',
      'Pós-análise de sinais (postmortem)',
      'Métricas de aderência ao plano',
    ]}
  />
);

import { Card, PageHeader, Badge } from '@/components/ui/primitives';

const ROWS: [string, string, 'warn' | 'success' | 'neutral'][] = [
  ['Modo de dados', 'SIMULADO (demonstração)', 'warn'],
  ['Provedor de dados B3', 'Não configurado — a ser avaliado e validado', 'neutral'],
  ['Execução de ordens', 'Inexistente nesta plataforma', 'success'],
  ['Integração com corretora', 'Inexistente nesta plataforma', 'success'],
  ['Segredos e chaves', 'Somente em variáveis de ambiente (nunca na interface)', 'success'],
];
export function SettingsPage() {
  return (
    <>
      <PageHeader
        title="Configurações"
        description="Estado do ambiente e salvaguardas de segurança."
      />
      <Card title="Ambiente">
        <dl className="divide-y divide-line">
          {ROWS.map(([k, v, tone]) => (
            <div key={k} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
              <dt className="text-sm text-subtle">{k}</dt>
              <dd>
                <Badge tone={tone}>{v}</Badge>
              </dd>
            </div>
          ))}
        </dl>
      </Card>
    </>
  );
}

import { Construction } from 'lucide-react';
import { Card, PageHeader } from '@/components/ui/primitives';

export function ModulePlaceholder({
  title,
  description,
  planned,
}: {
  title: string;
  description: string;
  planned: string[];
}) {
  return (
    <>
      <PageHeader title={title} description={description} />
      <Card>
        <div className="flex items-start gap-3">
          <Construction className="mt-0.5 h-5 w-5 shrink-0 text-warn" aria-hidden />
          <div>
            <p className="text-sm font-medium">
              Módulo planejado — ainda não implementado nesta etapa.
            </p>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-subtle">
              {planned.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </div>
        </div>
      </Card>
    </>
  );
}

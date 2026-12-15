import type { ReactNode } from 'react';
import type { AsyncState } from '@/data/useAsync';
import { EmptyState, ErrorState, LoadingState } from './primitives';

/** Renderiza os 3 estados obrigatórios: carregando, erro e ausência de dados. */
export function AsyncView<T>({
  state,
  onRetry,
  isEmpty,
  emptyTitle = 'Sem dados',
  emptyHint,
  lines,
  children,
}: {
  state: AsyncState<T>;
  onRetry?: () => void;
  isEmpty?: (d: T) => boolean;
  emptyTitle?: string;
  emptyHint?: string;
  lines?: number;
  children: (data: T) => ReactNode;
}) {
  if (state.status === 'loading') return <LoadingState lines={lines} />;
  if (state.status === 'error') return <ErrorState error={state.error} onRetry={onRetry} />;
  if (isEmpty?.(state.data)) return <EmptyState title={emptyTitle} hint={emptyHint} />;
  return <>{children(state.data)}</>;
}

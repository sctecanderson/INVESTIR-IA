import { useCallback, useRef, useState } from 'react';
import type { WriteResult } from '@/domain/journal';
import { IdempotencyKeeper } from './idempotency';

/** Envio de escrita com chave de idempotência estável por conteúdo, estado de ocupado e erro. */
export function useWrite(onDone: (r: WriteResult) => void) {
  const keeper = useRef(new IdempotencyKeeper());
  const busyRef = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const run = useCallback(
    async (signature: string, call: (key: string) => Promise<WriteResult>) => {
      if (busyRef.current) return; // evita duplo clique
      busyRef.current = true;
      setBusy(true);
      setError(null);
      try {
        const r = await call(keeper.current.keyFor(signature));
        keeper.current.clear();
        onDone(r);
      } catch (e) {
        setError(e instanceof Error ? e : new Error(String(e)));
      } finally {
        busyRef.current = false;
        setBusy(false);
      }
    },
    [onDone],
  );
  return { run, busy, error, clearError: () => setError(null) };
}

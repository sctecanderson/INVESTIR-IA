import { useCallback, useEffect, useRef, useState } from 'react';

export type AsyncState<T> =
  { status: 'loading' } | { status: 'error'; error: Error } | { status: 'ready'; data: T };

/** Carrega dados assíncronos; recarrega quando `deps` mudam e expõe `reload`. */
export function useAsync<T>(
  fn: () => Promise<T>,
  deps: unknown[],
  /** Mudanças aqui recarregam em silêncio (sem voltar ao estado de loading). */
  refreshKeys: unknown[] = [],
): AsyncState<T> & { reload: () => void } {
  const [state, setState] = useState<AsyncState<T>>({ status: 'loading' });
  const [nonce, setNonce] = useState(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;

  useEffect(() => {
    let alive = true;
    setState({ status: 'loading' });
    fnRef.current().then(
      (data) => alive && setState({ status: 'ready', data }),
      (e: unknown) =>
        alive &&
        setState({ status: 'error', error: e instanceof Error ? e : new Error(String(e)) }),
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce]);

  const firstRefresh = useRef(true);
  useEffect(() => {
    if (firstRefresh.current) {
      firstRefresh.current = false;
      return;
    }
    let alive = true;
    fnRef.current().then(
      (data) => alive && setState({ status: 'ready', data }),
      () => undefined, // falha em atualização silenciosa mantém os dados atuais
    );
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, refreshKeys);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, reload };
}

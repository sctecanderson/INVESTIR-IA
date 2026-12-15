import { createContext, useContext, type ReactNode } from 'react';
import { DATA_SOURCE } from '@/data';
import { JournalApi } from '@/data/api/JournalApi';

/**
 * O Diário só existe com a API real (persistência em PostgreSQL). Em modo `mock` não há cliente:
 * a página mostra a indisponibilidade e NUNCA fabrica operações ou resultados.
 */
const defaultApi: JournalApi | null =
  DATA_SOURCE === 'api' ? new JournalApi(import.meta.env.VITE_API_URL ?? '') : null;

const Ctx = createContext<JournalApi | null>(defaultApi);

export function JournalApiProvider({
  api,
  children,
}: {
  api: JournalApi | null;
  children: ReactNode;
}) {
  return <Ctx.Provider value={api}>{children}</Ctx.Provider>;
}
export const useJournalApi = () => useContext(Ctx);

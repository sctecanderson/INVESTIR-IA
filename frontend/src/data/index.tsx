import { createContext, useContext, type ReactNode } from 'react';
import type { DataProvider } from './DataProvider';
import { MockProvider } from './mock/MockProvider';

const defaultProvider: DataProvider = new MockProvider(350);
const Ctx = createContext<DataProvider>(defaultProvider);

export function DataProviderContext({
  provider,
  children,
}: {
  provider?: DataProvider;
  children: ReactNode;
}) {
  return <Ctx.Provider value={provider ?? defaultProvider}>{children}</Ctx.Provider>;
}

export const useDataProvider = () => useContext(Ctx);

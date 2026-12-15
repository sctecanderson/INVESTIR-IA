import { createContext, useContext, type ReactNode } from 'react';
import { ApiProvider } from './api/ApiProvider';
import type { DataProvider } from './DataProvider';
import { MockProvider } from './mock/MockProvider';

export type DataSource = 'mock' | 'api';
export const DATA_SOURCE: DataSource = import.meta.env.VITE_DATA_SOURCE === 'api' ? 'api' : 'mock';

export function createProvider(source: DataSource = DATA_SOURCE): DataProvider {
  const mock = new MockProvider(source === 'mock' ? 350 : 0);
  // Base vazia = mesma origem (proxy do Vite em dev). Em produção, definir VITE_API_URL.
  return source === 'api' ? new ApiProvider(import.meta.env.VITE_API_URL ?? '', mock) : mock;
}

const defaultProvider = createProvider();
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

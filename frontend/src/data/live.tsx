import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import type { GateReason, Symbol } from '@/domain/types';

export type LiveStatus = 'off' | 'connecting' | 'open' | 'closed';

export interface LiveBlock {
  symbol: Symbol;
  signalsAllowed: boolean;
  reasons: GateReason[];
}

export interface LiveState {
  status: LiveStatus;
  /** Incrementa a cada evento de sinal: telas observam para recarregar. */
  signalVersion: number;
  /** Último estado de dados informado pelo servidor (gate de sinais). */
  gate: LiveBlock[] | null;
  serverClock: string | null;
}

const OFF: LiveState = { status: 'off', signalVersion: 0, gate: null, serverClock: null };
const Ctx = createContext<LiveState>(OFF);
export const useLive = () => useContext(Ctx);

export function defaultWsUrl(): string {
  const explicit = import.meta.env.VITE_WS_URL;
  if (explicit) return explicit;
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
  return `${proto}://${window.location.host}/api/v1/ws/stream`;
}

/** Conecta ao stream do backend com reconexão exponencial. `enabled=false` mantém o contexto desligado. */
export function LiveProvider({
  enabled,
  url,
  children,
  socketFactory = (u: string) => new WebSocket(u),
}: {
  enabled: boolean;
  url?: string;
  children: ReactNode;
  socketFactory?: (url: string) => WebSocket;
}) {
  const [state, setState] = useState<LiveState>(enabled ? { ...OFF, status: 'connecting' } : OFF);
  const factory = useRef(socketFactory);
  factory.current = socketFactory;

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    let ws: WebSocket | null = null;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const target = url ?? defaultWsUrl();

    const connect = () => {
      setState((s) => ({ ...s, status: 'connecting' }));
      ws = factory.current(target);
      ws.onopen = () => {
        retry = 0;
        setState((s) => ({ ...s, status: 'open' }));
      };
      ws.onmessage = (ev: MessageEvent) => {
        let msg: { type?: string; [k: string]: unknown };
        try {
          msg = JSON.parse(String(ev.data));
        } catch {
          return;
        }
        if (msg.type === 'signal') setState((s) => ({ ...s, signalVersion: s.signalVersion + 1 }));
        else if (msg.type === 'data_status')
          setState((s) => ({
            ...s,
            gate: msg.status as LiveBlock[],
            serverClock: String(msg.clock ?? ''),
          }));
        else if (msg.type === 'blocked')
          setState((s) => ({ ...s, signalVersion: s.signalVersion + 1 }));
      };
      ws.onclose = () => {
        if (!alive) return;
        setState((s) => ({ ...s, status: 'closed' }));
        timer = setTimeout(connect, Math.min(15000, 500 * 2 ** retry++));
      };
    };
    connect();
    return () => {
      alive = false;
      if (timer) clearTimeout(timer);
      if (ws) {
        ws.onclose = null;
        ws.close();
      }
    };
  }, [enabled, url]);

  const value = useMemo(() => state, [state]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

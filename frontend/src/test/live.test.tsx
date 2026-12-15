import { act, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LiveBanner } from '@/components/layout/LiveBanner';
import { DataProviderContext } from '@/data';
import type { DataProvider } from '@/data/DataProvider';
import { LiveProvider, useLive } from '@/data/live';
import { MockProvider } from '@/data/mock/MockProvider';
import { RadarPage } from '@/modules/radar/RadarPage';

class FakeSocket {
  static all: FakeSocket[] = [];
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  closed = false;
  constructor(readonly url: string) {
    FakeSocket.all.push(this);
  }
  close() {
    this.closed = true;
  }
  open() {
    this.onopen?.();
  }
  send_(obj: unknown) {
    this.onmessage?.({ data: JSON.stringify(obj) } as MessageEvent);
  }
}
const factory = (u: string) => new FakeSocket(u) as unknown as WebSocket;
const last = () => FakeSocket.all[FakeSocket.all.length - 1]!;

function Probe() {
  const l = useLive();
  return <p data-testid="probe">{`${l.status}|${l.signalVersion}`}</p>;
}

beforeEach(() => {
  FakeSocket.all = [];
});
afterEach(() => vi.useRealTimers());

describe('LiveProvider (WebSocket)', () => {
  it('fica desligado em modo mock', () => {
    render(
      <LiveProvider enabled={false} socketFactory={factory}>
        <Probe />
      </LiveProvider>,
    );
    expect(screen.getByTestId('probe')).toHaveTextContent('off|0');
    expect(FakeSocket.all).toHaveLength(0);
  });

  it('conecta, conta eventos de sinal e publica o estado do gate', async () => {
    render(
      <LiveProvider enabled url="ws://x/stream" socketFactory={factory}>
        <Probe />
        <LiveBanner />
      </LiveProvider>,
    );
    expect(last().url).toBe('ws://x/stream');
    act(() => last().open());
    expect(screen.getByTestId('probe')).toHaveTextContent('open|0');
    expect(screen.getByText(/Fluxo ao vivo \(simulado\)/)).toBeInTheDocument();
    act(() => last().send_({ type: 'signal', action: 'created' }));
    expect(screen.getByTestId('probe')).toHaveTextContent('open|1');
    expect(screen.queryByRole('alert')).toBeNull();
    act(() =>
      last().send_({
        type: 'data_status',
        clock: 'x',
        status: [
          {
            symbol: 'WIN',
            signalsAllowed: false,
            reasons: [{ code: 'DADOS_DESATUALIZADOS', message: 'Último dado tem 600s' }],
          },
        ],
      }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /Geração de sinais bloqueada.*WIN: Último dado tem 600s/,
    );
  });

  it('ignora mensagens inválidas e reconecta após queda', () => {
    vi.useFakeTimers();
    render(
      <LiveProvider enabled socketFactory={factory}>
        <Probe />
      </LiveProvider>,
    );
    act(() => last().open());
    act(() => last().onmessage?.({ data: 'não é json' } as MessageEvent));
    expect(screen.getByTestId('probe')).toHaveTextContent('open|0');
    act(() => last().onclose?.());
    expect(screen.getByTestId('probe')).toHaveTextContent('closed');
    act(() => void vi.advanceTimersByTime(600));
    expect(FakeSocket.all).toHaveLength(2);
  });

  it('fecha o socket ao desmontar', () => {
    const { unmount } = render(
      <LiveProvider enabled socketFactory={factory}>
        <Probe />
      </LiveProvider>,
    );
    const s = last();
    unmount();
    expect(s.closed).toBe(true);
  });
});

describe('Radar IA atualiza com eventos ao vivo', () => {
  it('recarrega sinais em silêncio quando chega evento de sinal', async () => {
    const base = new MockProvider();
    const getSignals = vi.fn(() => base.getSignals());
    const provider = Object.assign(Object.create(base) as DataProvider, { getSignals });
    render(
      <DataProviderContext provider={provider}>
        <LiveProvider enabled socketFactory={factory}>
          <MemoryRouter>
            <RadarPage />
          </MemoryRouter>
        </LiveProvider>
      </DataProviderContext>,
    );
    await screen.findAllByRole('article');
    expect(getSignals).toHaveBeenCalledTimes(1);
    act(() => last().send_({ type: 'signal', action: 'changed' }));
    await waitFor(() => expect(getSignals).toHaveBeenCalledTimes(2));
    expect(screen.queryByRole('status')).toBeNull(); // sem piscar o "carregando"
    expect(screen.getAllByRole('article').length).toBeGreaterThan(0);
  });
});

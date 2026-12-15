import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { DataProviderContext } from '@/data';
import type { DataProvider } from '@/data/DataProvider';
import { mockAnalysis } from '@/data/mock/analysis';
import { MockProvider } from '@/data/mock/MockProvider';
import type { SignalAnalysis } from '@/domain/types';
import { AiExplanation } from './AiExplanation';

function withProvider(over: Partial<DataProvider>) {
  const p = Object.assign(new MockProvider(0), over) as DataProvider;
  return render(
    <DataProviderContext provider={p}>
      <AiExplanation signalId="SIM-WIN-00001" />
    </DataProviderContext>,
  );
}

describe('AiExplanation', () => {
  it('só consulta a IA quando o usuário pede e separa fatos de interpretações', async () => {
    let calls = 0;
    withProvider({
      requestSignalAnalysis: async () => {
        calls++;
        return mockAnalysis('SIM-WIN-00001');
      },
    });
    expect(calls).toBe(0);
    await userEvent.click(screen.getByRole('button', { name: 'Explicar com IA' }));
    expect(await screen.findByText('Fatos disponíveis')).toBeInTheDocument();
    expect(screen.getByText('Interpretações (não são fatos)')).toBeInTheDocument();
    expect(screen.getByText('Informações ausentes')).toBeInTheDocument();
    expect(screen.getByText('Lista definida pelo servidor, não pela IA.')).toBeInTheDocument();
    expect(screen.queryByText(/não fornecido à IA/)).toBeNull();
    expect(screen.getByText(/não é probabilidade de lucro/)).toBeInTheDocument();
    expect(calls).toBe(1);
  });

  it('quando a IA está indisponível informa que o motor segue operando', async () => {
    const failed: SignalAnalysis = {
      ...mockAnalysis('SIM-WIN-00001'),
      status: 'TIMEOUT',
      explanation: null,
      error: 'A IA demorou mais que o limite e foi interrompida.',
    };
    withProvider({ requestSignalAnalysis: async () => failed });
    await userEvent.click(screen.getByRole('button', { name: 'Explicar com IA' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /motor quantitativo continua operando/,
    );
  });

  it('erro de rede/limite também não quebra a tela', async () => {
    withProvider({
      requestSignalAnalysis: async () => {
        throw new Error('Limite de análises por minuto atingido.');
      },
    });
    await userEvent.click(screen.getByRole('button', { name: 'Explicar com IA' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/Limite de análises/));
  });

  it('mostra análise já gravada sem nova chamada', async () => {
    withProvider({ getSignalAnalysis: async () => mockAnalysis('SIM-WIN-00001') });
    expect(await screen.findByRole('button', { name: 'Atualizar explicação' })).toBeInTheDocument();
  });
});

import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type { JournalEvent } from '@/domain/journal';
import { EventTrail } from './EventTrail';

const ev = (
  id: number,
  type: string,
  payload: Record<string, unknown> = {},
  extra: Partial<JournalEvent> = {},
): JournalEvent => ({
  id,
  type,
  occurredAt: '2026-12-15T13:00:00Z',
  recordedAt: '2026-12-15T13:00:00Z',
  payload,
  corrects: null,
  reason: null,
  ...extra,
});

const BASE = [
  ev(1, 'REGISTRADA'),
  ev(2, 'ABERTA', { entryPrice: '128000' }),
  ev(3, 'ENCERRADA', { exitPrice: '128150', exitReason: 'MANUAL' }),
];
const item = (id: number) => document.querySelector(`li[data-event-id="${id}"]`) as HTMLElement;

describe('EventTrail — auditoria visual', () => {
  it('sem correções: sem marcas de correção e eventos com número', () => {
    render(<EventTrail events={BASE} canCorrect onCorrect={() => undefined} />);
    expect(screen.queryByText('Corrigido')).not.toBeInTheDocument();
    expect(within(item(3)).getByText('#3')).toBeInTheDocument();
    expect(within(item(3)).getByRole('button', { name: 'Corrigir' })).toBeInTheDocument();
  });

  it('marca o original como corrigido, aponta quem corrigiu e mostra o motivo', () => {
    const events = [
      ...BASE,
      ev(7, 'NOTA', { text: 'ok' }),
      ev(
        8,
        'CORRIGIDA',
        { exitPrice: '128140' },
        { corrects: 3, reason: 'Saída digitada errada.' },
      ),
    ];
    render(<EventTrail events={events} canCorrect onCorrect={() => undefined} />);
    const orig = item(3);
    expect(within(orig).getByText('Corrigido')).toBeInTheDocument();
    expect(orig).toHaveTextContent('Corrigido pelo evento #8 — motivo: Saída digitada errada.');
    // o original continua exibindo os SEUS valores, inalterados
    expect(orig).toHaveTextContent('Valor original');
    expect(orig).toHaveTextContent('Preço de saída: 128.150');
    expect(orig).toHaveTextContent('Motivo de saída: MANUAL');
    const corr = item(8);
    expect(corr).toHaveTextContent('Corrige o evento #3 (Encerrada)');
    expect(corr).toHaveTextContent('Motivo: Saída digitada errada.');
    expect(corr).toHaveTextContent('128.150 → 128.140'); // antes → depois, ambos vindos da API
    expect(corr.textContent).not.toMatch(/Motivo de saída/); // o motivo de saída não foi tocado
    // eventos não relacionados não ganham marcas
    expect(within(item(2)).queryByText('Corrigido')).not.toBeInTheDocument();
    expect(within(item(7)).queryByText('Corrigido')).not.toBeInTheDocument();
  });

  it('correções encadeadas: "antes" é o valor vigente imediatamente anterior', () => {
    const events = [
      ...BASE,
      ev(4, 'CORRIGIDA', { exitPrice: '128140' }, { corrects: 3, reason: 'Primeira.' }),
      ev(5, 'CORRIGIDA', { exitPrice: '128145' }, { corrects: 3, reason: 'Segunda.' }),
    ];
    render(<EventTrail events={events} canCorrect onCorrect={() => undefined} />);
    expect(item(4)).toHaveTextContent('128.150 → 128.140');
    expect(item(5)).toHaveTextContent('128.140 → 128.145');
    expect(item(3)).toHaveTextContent('Corrigido pelo evento #4 — motivo: Primeira.');
    expect(item(3)).toHaveTextContent('Corrigido pelo evento #5 — motivo: Segunda.');
    expect(within(item(3)).getByRole('button', { name: 'Corrigir novamente' })).toBeInTheDocument();
  });

  it('não inventa dados: campo sem valor anterior na API aparece sem "antes"', () => {
    const events = [
      ...BASE,
      ev(4, 'CORRIGIDA', { exitReason: 'ALVO' }, { corrects: 2, reason: 'x' }),
    ];
    render(<EventTrail events={events} canCorrect onCorrect={() => undefined} />);
    expect(item(4)).toHaveTextContent('Motivo de saída: ALVO');
    expect(item(4).textContent).not.toContain('→'); // ABERTA não tem exitReason para comparar
  });

  it('só oferece "Corrigir" se a API permite e apenas em ABERTA/ENCERRADA', async () => {
    const onCorrect = vi.fn();
    const { rerender } = render(<EventTrail events={BASE} canCorrect onCorrect={onCorrect} />);
    expect(screen.getAllByRole('button', { name: /Corrigir/ })).toHaveLength(2);
    await userEvent.click(within(item(2)).getByRole('button', { name: 'Corrigir' }));
    expect(onCorrect).toHaveBeenCalledWith(BASE[1]);
    rerender(<EventTrail events={BASE} canCorrect={false} onCorrect={onCorrect} />);
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});

import { describe, expect, it } from 'vitest';
import { IdempotencyKeeper } from './idempotency';

describe('IdempotencyKeeper', () => {
  it('reaproveita a chave para o mesmo conteúdo e troca quando muda ou após sucesso', () => {
    const k = new IdempotencyKeeper();
    const a = k.keyFor('x');
    expect(k.keyFor('x')).toBe(a);
    expect(k.keyFor('y')).not.toBe(a);
    const b = k.keyFor('y');
    k.clear();
    expect(k.keyFor('y')).not.toBe(b);
  });
});

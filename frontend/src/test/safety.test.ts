import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

const SRC = resolve(process.cwd(), 'src');
const files = walk(SRC).filter((f) => /\.(ts|tsx)$/.test(f) && !/\.test\.|\/test\//.test(f));

describe('salvaguardas (seção 8)', () => {
  it('não há código de envio de ordens nem integração com corretora', () => {
    const bad =
      /(placeOrder|sendOrder|submitOrder|executeOrder|createOrder|\/api\/orders|metatrader|btg|xp inc|clear corretora)/i;
    const hits = files.filter((f) => bad.test(readFileSync(f, 'utf8')));
    expect(hits).toEqual([]);
  });

  it('não há segredos embutidos', () => {
    const bad = /(sk-ant-|api[_-]?key\s*[:=]\s*['"][A-Za-z0-9]{12,})/i;
    expect(files.filter((f) => bad.test(readFileSync(f, 'utf8')))).toEqual([]);
  });

  it('a chave da Anthropic nunca é referenciada no frontend', () => {
    const bad = /(ANTHROPIC_API_KEY|api\.anthropic\.com|@anthropic-ai)/i;
    expect(files.filter((f) => bad.test(readFileSync(f, 'utf8')))).toEqual([]);
  });

  it('dados reais não são importados fora de data/', () => {
    const offenders = files.filter(
      (f) =>
        !f.includes('/data/') &&
        /from ['"]@\/data\/mock\/(MockProvider|candles|signals)/.test(readFileSync(f, 'utf8')),
    );
    expect(offenders).toEqual([]);
  });
});

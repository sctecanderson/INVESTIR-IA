/**
 * Utilitários para valores Decimal em TEXTO. Nunca convertem para `number`: a formatação opera
 * sobre os dígitos, então não há perda de precisão (ex.: "123456789.1234").
 */
const DEC = /^-?\d+(\.\d+)?$/;

export const isDecimalText = (s: string) => DEC.test(s);

/** Entrada do usuário (aceita vírgula) → texto Decimal canônico, ou null se inválida. */
export function parseDecimalInput(raw: string): string | null {
  const s = raw.trim().replace(',', '.');
  return /^\d+(\.\d{1,4})?$/.test(s) ? s : null;
}

function group(int: string): string {
  return int.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

/** Arredonda (meio para cima, em módulo) um Decimal textual para `places` casas — só para exibição. */
export function roundDecimal(s: string, places: number): string {
  if (!DEC.test(s)) return s;
  const neg = s.startsWith('-');
  const [i = '0', f = ''] = (neg ? s.slice(1) : s).split('.');
  if (f.length <= places) return s;
  const scaled =
    BigInt(i + f.slice(0, places).padEnd(places, '0')) + (f.charCodeAt(places) >= 53 ? 1n : 0n);
  let digits = scaled.toString().padStart(places + 1, '0');
  const int = digits.slice(0, digits.length - places);
  digits = places ? `${int}.${digits.slice(digits.length - places)}` : int;
  return neg && /[1-9]/.test(digits) ? `-${digits}` : digits;
}

/** Formata em pt-BR (milhar com ponto, vírgula decimal) preservando todos os dígitos até `max`. */
export function fmtDecimal(
  s: string | null | undefined,
  opts: { min?: number; max?: number; signed?: boolean } = {},
): string {
  if (s === null || s === undefined || s === '') return '—';
  const { min = 2, max = 4, signed = false } = opts;
  if (!DEC.test(s)) return s;
  const r = roundDecimal(s, max);
  const neg = r.startsWith('-');
  const [i = '0', f0 = ''] = (neg ? r.slice(1) : r).split('.');
  let f = f0;
  while (f.length > min && f.endsWith('0')) f = f.slice(0, -1);
  f = f.padEnd(min, '0');
  const body = f ? `${group(i)},${f}` : group(i);
  const zero = !/[1-9]/.test(body);
  const sign = neg && !zero ? '-' : signed && !zero ? '+' : '';
  return `${sign}${body}`;
}

/** Sinal do valor textual: -1, 0 ou 1. */
export function decSign(s: string | null | undefined): -1 | 0 | 1 {
  if (!s || !DEC.test(s)) return 0;
  if (!/[1-9]/.test(s)) return 0;
  return s.startsWith('-') ? -1 : 1;
}

/** Razão (ex.: taxa de acerto "0.6000") → "60,00%" por deslocamento de casas, sem float. */
export function fmtRatioPct(s: string | null | undefined, places = 1): string {
  if (!s || !DEC.test(s)) return '—';
  const neg = s.startsWith('-');
  const [i = '0', f = ''] = (neg ? s.slice(1) : s).split('.');
  const shifted = `${i}${f.slice(0, 2).padEnd(2, '0')}.${f.slice(2)}`.replace(/^0+(?=\d)/, '');
  return `${fmtDecimal(`${neg ? '-' : ''}${shifted.endsWith('.') ? shifted.slice(0, -1) : shifted}`, { min: places, max: places })}%`;
}

/** Igualdade numérica de Decimais textuais (ignora zeros à direita: "5000" = "5000.0000"). */
export function decEq(a: string | null | undefined, b: string | null | undefined): boolean {
  if (!a || !b || !DEC.test(a) || !DEC.test(b)) return false;
  const norm = (x: string) => {
    const [i = '0', f = ''] = x.split('.');
    const fr = f.replace(/0+$/, '');
    return `${i.replace(/^0+(?=\d)/, '')}${fr ? `.${fr}` : ''}`;
  };
  return norm(a) === norm(b);
}

import { describe, expect, it } from 'vitest';
import { decSign, fmtDecimal, fmtRatioPct, parseDecimalInput, roundDecimal } from './decimal';

describe('decimal textual (sem float)', () => {
  it('preserva todos os dígitos de números grandes', () => {
    expect(fmtDecimal('9999999999.9999')).toBe('9.999.999.999,9999');
    expect(fmtDecimal('12345678901234567890.1234')).toBe('12.345.678.901.234.567.890,1234');
    // 0.1 + 0.2 em float daria 0.30000000000000004; aqui o texto é o dado
    expect(fmtDecimal('0.3000')).toBe('0,30');
  });
  it('mostra no mínimo `min` casas e remove zeros à direita acima disso', () => {
    expect(fmtDecimal('128000', { min: 0 })).toBe('128.000');
    expect(fmtDecimal('128000.5000', { min: 0 })).toBe('128.000,5');
    expect(fmtDecimal('5.5', { min: 2 })).toBe('5,50');
  });
  it('sinaliza positivo/negativo e nunca mostra "-0"', () => {
    expect(fmtDecimal('10.00', { signed: true })).toBe('+10,00');
    expect(fmtDecimal('-10.5')).toBe('-10,50');
    expect(fmtDecimal('-0.0000', { signed: true })).toBe('0,00');
    expect(decSign('-0.001')).toBe(-1);
    expect(decSign('0.000')).toBe(0);
  });
  it('arredonda só para exibição, meio para cima em módulo', () => {
    expect(roundDecimal('1.23456', 4)).toBe('1.2346');
    expect(roundDecimal('-1.23455', 4)).toBe('-1.2346');
    expect(roundDecimal('0.99999', 2)).toBe('1.00');
    expect(roundDecimal('-0.001', 2)).toBe('0.00');
  });
  it('valores nulos/ausentes viram travessão e texto inválido é devolvido sem alterar', () => {
    expect(fmtDecimal(null)).toBe('—');
    expect(fmtDecimal(undefined)).toBe('—');
    expect(fmtDecimal('abc')).toBe('abc');
  });
  it('razão vira percentual por deslocamento de casas', () => {
    expect(fmtRatioPct('0.6000')).toBe('60,0%');
    expect(fmtRatioPct('0.0555', 2)).toBe('5,55%');
    expect(fmtRatioPct('1.0000')).toBe('100,0%');
    expect(fmtRatioPct(null)).toBe('—');
  });
  it('entrada do usuário: aceita vírgula, até 4 casas, sem sinal', () => {
    expect(parseDecimalInput(' 128.000,5'.replace('.', ''))).toBe('128000.5');
    expect(parseDecimalInput('5,25')).toBe('5.25');
    expect(parseDecimalInput('1.12345')).toBeNull();
    expect(parseDecimalInput('-1')).toBeNull();
    expect(parseDecimalInput('1e5')).toBeNull();
    expect(parseDecimalInput('')).toBeNull();
  });
});

/**
 * Tests TDD para helpers de formato de fechas (D14 + D15 + D16 + D18).
 *
 * Estos tests asertan valores exactos con golden inputs/outputs. Cualquier
 * cambio de comportamiento debe romperlos y forzar update consciente.
 *
 * Lecciones documentadas en gestion-pdfs/plan.md §2.6.6, §2.6.7, §2.6.8.
 */

import {
  formatPeriodEs,
  formatShortDateEs,
  formatPeriodRangeShortEs,
} from './date-format';

describe('formatPeriodEs (D14 — sin shift TZ)', () => {
  it('formatea "YYYY-MM-DD" → "Mes YYYY" en español', () => {
    expect(formatPeriodEs('2025-12-26')).toBe('Diciembre 2025');
    expect(formatPeriodEs('2026-01-25')).toBe('Enero 2026');
    expect(formatPeriodEs('2026-09-15')).toBe('Setiembre 2026');
  });

  it('usa "Setiembre" con s (convención RAE)', () => {
    expect(formatPeriodEs('2025-09-01')).toBe('Setiembre 2025');
  });

  it('no aplica shift de timezone para fechas del 1 del mes (caso límite D14)', () => {
    // new Date("2025-10-01") en UTC-5 → 2025-09-30 → "septiembre" si usás Date.
    // Splittear el string evita el bug.
    expect(formatPeriodEs('2025-10-01')).toBe('Octubre 2025');
  });

  it('retorna null para entradas vacías/inválidas', () => {
    expect(formatPeriodEs(null)).toBeNull();
    expect(formatPeriodEs(undefined)).toBeNull();
    expect(formatPeriodEs('')).toBeNull();
    expect(formatPeriodEs('not-a-date')).toBeNull();
    expect(formatPeriodEs('2025-13-01')).toBeNull(); // mes inválido
  });
});

describe('formatShortDateEs (D16 — fecha límite de pago)', () => {
  it('formatea "YYYY-MM-DD" → "DD mmm YYYY"', () => {
    expect(formatShortDateEs('2026-02-23')).toBe('23 feb 2026');
    expect(formatShortDateEs('2025-12-26')).toBe('26 dic 2025');
    expect(formatShortDateEs('2026-01-25')).toBe('25 ene 2026');
  });

  it('mes abreviado en minúsculas (set, no sep, según convención del proyecto)', () => {
    expect(formatShortDateEs('2025-09-15')).toBe('15 set 2025');
  });

  it('retorna null para entradas inválidas', () => {
    expect(formatShortDateEs(null)).toBeNull();
    expect(formatShortDateEs(undefined)).toBeNull();
    expect(formatShortDateEs('2026-13-01')).toBeNull();
    expect(formatShortDateEs('2026-02')).toBeNull(); // sin día
  });
});

describe('formatPeriodRangeShortEs (D18 — años explícitos cuando cruza año)', () => {
  it('omite años cuando inicio y fin son del mismo año', () => {
    expect(formatPeriodRangeShortEs('2026-02-26', '2026-03-25')).toBe('26 feb - 25 mar');
    expect(formatPeriodRangeShortEs('2026-01-01', '2026-01-31')).toBe('1 ene - 31 ene');
  });

  it('incluye años explícitos cuando inicio y fin son de años distintos', () => {
    expect(formatPeriodRangeShortEs('2025-12-26', '2026-01-25')).toBe(
      '26 dic 2025 - 25 ene 2026',
    );
    expect(formatPeriodRangeShortEs('2024-12-26', '2025-01-25')).toBe(
      '26 dic 2024 - 25 ene 2025',
    );
  });

  it('retorna null si alguna fecha es null/inválida', () => {
    expect(formatPeriodRangeShortEs(null, '2026-01-25')).toBeNull();
    expect(formatPeriodRangeShortEs('2025-12-26', null)).toBeNull();
    expect(formatPeriodRangeShortEs(null, null)).toBeNull();
    expect(formatPeriodRangeShortEs('2025-12-26', '2026-13-25')).toBeNull();
  });
});

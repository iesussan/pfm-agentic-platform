/**
 * Helper compartido para formatear fechas `YYYY-MM-DD` en español.
 *
 * D14 (spec.md §3.7 + plan.md §2.6.6 B): NO usar `new Date("YYYY-MM-DD")` +
 * `toLocaleDateString('es-PE', ...)` porque JS parsea como UTC y aplica
 * timezone local al formatear, causando shift -1 día en zonas UTC-5 (Lima).
 *
 * Este helper splittea la cadena ISO y mapea el mes vía array, evitando
 * totalmente el constructor `Date`.
 */

export const MONTHS_ES = [
  'Enero',
  'Febrero',
  'Marzo',
  'Abril',
  'Mayo',
  'Junio',
  'Julio',
  'Agosto',
  'Setiembre',
  'Octubre',
  'Noviembre',
  'Diciembre',
] as const;

const MONTHS_ES_SHORT = [
  'ene',
  'feb',
  'mar',
  'abr',
  'may',
  'jun',
  'jul',
  'ago',
  'set',
  'oct',
  'nov',
  'dic',
] as const;

/** Formatea "YYYY-MM-DD" como "Mes YYYY" (ej. "Diciembre 2025"). */
export function formatPeriodEs(isoDate: string | null | undefined): string | null {
  if (!isoDate) return null;
  const parts = isoDate.split('-');
  if (parts.length < 2) return null;
  const monthIdx = Number(parts[1]) - 1;
  const year = parts[0];
  if (Number.isNaN(monthIdx) || monthIdx < 0 || monthIdx > 11) return null;
  return `${MONTHS_ES[monthIdx]} ${year}`;
}

/** Formatea "YYYY-MM-DD" como "DD mmm YYYY" (ej. "23 feb 2026"). D16. */
export function formatShortDateEs(isoDate: string | null | undefined): string | null {
  if (!isoDate) return null;
  const parts = isoDate.split('-');
  if (parts.length < 3) return null;
  const day = Number(parts[2]);
  const monthIdx = Number(parts[1]) - 1;
  const year = parts[0];
  if (Number.isNaN(day) || Number.isNaN(monthIdx) || monthIdx < 0 || monthIdx > 11) return null;
  return `${day} ${MONTHS_ES_SHORT[monthIdx]} ${year}`;
}

/** Formatea un rango "YYYY-MM-DD" → "YYYY-MM-DD" en formato corto en español.
 *
 * - Mismo año (e.g. 2026-01-01 → 2026-01-31):  "1 ene - 31 ene"
 *   (el año del contenedor ya da contexto; agregarlo aquí es ruido).
 * - Años distintos (e.g. 2025-12-26 → 2026-01-25): "26 dic 2025 - 25 ene 2026"
 *   (sin años sería ambiguo: ¿2024-2025? ¿2025-2026? ¿2026-2027?).
 */
export function formatPeriodRangeShortEs(
  startIso: string | null | undefined,
  endIso: string | null | undefined,
): string | null {
  if (!startIso || !endIso) return null;
  const s = startIso.split('-');
  const e = endIso.split('-');
  if (s.length < 3 || e.length < 3) return null;
  const sYear = s[0];
  const sMonth = Number(s[1]) - 1;
  const sDay = Number(s[2]);
  const eYear = e[0];
  const eMonth = Number(e[1]) - 1;
  const eDay = Number(e[2]);
  if ([sDay, sMonth, eDay, eMonth].some((n) => Number.isNaN(n))) return null;
  if (sMonth < 0 || sMonth > 11 || eMonth < 0 || eMonth > 11) return null;

  const sLabel = `${sDay} ${MONTHS_ES_SHORT[sMonth]}`;
  const eLabel = `${eDay} ${MONTHS_ES_SHORT[eMonth]}`;
  if (sYear === eYear) {
    return `${sLabel} - ${eLabel}`;
  }
  return `${sLabel} ${sYear} - ${eLabel} ${eYear}`;
}

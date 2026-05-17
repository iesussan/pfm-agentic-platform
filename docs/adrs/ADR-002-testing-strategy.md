# ADR-002 — Estrategia de testing: pirámide TDD + BDD

- **Status**: Accepted
- **Date**: 2026-05-10
- **Decision-makers**: Equipo miluca
- **Trigger**: lecciones de `gestion-pdfs@v0.1.0` (D13, D14, D18, D19) — múltiples bugs algorítmicos llegaron a E2E manual por falta de tests con valores exactos en funciones puras.

## Contexto

Durante la implementación de `gestion-pdfs@v0.1.0` se descubrieron 4 bugs distintos en funciones puras (extractor de metadata, formatters de fecha) que un test TDD-honesto con valores exactos (golden) habría prevenido:

| Bug | Capa | Cómo se descubrió | Cómo lo hubiera prevenido TDD |
|---|---|---|---|
| D13 — regex matchea período de membresía | backend python pure function | E2E manual: UI mostraba "setiembre de 2025" | `assert try_extract_metadata(SAMPLE) == {period_start: date(2025,12,26), ...}` |
| D14 — `new Date()` shifta -1 día por TZ | frontend TS pure function | E2E manual: UI inconsistente entre vistas | `expect(formatPeriodEs('2025-12-26')).toBe('Diciembre 2025')` |
| D18 — rango con años ambiguos cuando cruza año | frontend TS pure function | observación visual del usuario | `expect(formatPeriodRangeShortEs('2025-12-26', '2026-01-25')).toBe('26 dic 2025 - 25 ene 2026')` |
| D19 — month index out-of-bounds → `undefined` en output | frontend TS pure function | **TDD lo encontró** al escribir el spec con golden inputs inválidos | (este test ya cubre el caso para siempre) |

Los tests que existían eran **tibios**: aserciones tipo *"si extrajo card_last4, debe tener 4 dígitos"* o *"el output es un dict"*. Pasan incluso cuando la lógica está rota.

## Decisión

Adoptar formalmente una **pirámide de tests** con TDD obligatorio para lógica determinística y BDD/E2E para flujos de usuario.

### Capa 1 — TDD Unit (obligatoria, escribir ANTES del código)

**Cuándo aplica**: cualquier función pura con input → output determinístico.

- Extractores, parsers (regex, JSON, XML, PDF text).
- Formatters (fechas, números, moneda).
- Validators.
- Computed signals derivados.
- Cálculos / agregaciones.

**Regla operativa**:

1. Escribir el test con **valor exacto** (golden) antes de escribir la función.
2. Si la función ya existe sin test exacto, escribirlo antes del próximo cambio (regla del boy scout).
3. **Rechazar tests "tibios"**: aserciones de tipo, longitud, presencia de keys. Solo aserciones de valor.

**Stack**:

- Backend: `pytest` con assertions directas. Fixtures golden viven en `FEATURES/<feature>/fixtures/` o `examples/<dominio>/`.
- Frontend: `jasmine` + Karma (ya provisto por Angular CLI). Specs co-localizados con el código (`*.spec.ts` junto al `*.ts`).

### Capa 2 — Integration (obligatoria para wiring crítico)

**Cuándo aplica**:

- Endpoints HTTP que tocan DB, Blob, o servicios externos.
- Wire de DI / providers (cuando hay riesgo de NG0201 tipo MSAL).
- Migrations + RLS policies.

**Stack**:

- Backend: `pytest` + FastAPI `TestClient` + Postgres real (Apple containers local) + mocks tipados de Azure SDK (ver `gestion-pdfs/plan §2.6.3` para patrón sync vs async).
- Frontend: smoke test de boot de la app (componente raíz) — diferido a feature 5 si no hay riesgo.

### Capa 3 — BDD / E2E (obligatoria desde feature 5 en adelante)

**Cuándo aplica**:

- Flujos completos de usuario que cruzan frontend ↔ backend ↔ persistencia.
- Estados reactivos cross-vista (dashboard ↔ list ↔ events).
- Integraciones con providers externos (auth, payment, blob).

**Stack**:

- **Playwright** con specs en formato Given / When / Then o equivalente legible.
- Fixtures de usuario con bypass de OAuth (mockear `AuthService.setSession` directamente, no popups reales).
- Evidencias automáticas (screenshots, traces) generadas por Playwright en `evidencias/<feature>/playwright/`.

**Para `gestion-pdfs@v0.1.0`**: retroactivar Playwright en v0.2.0 (no bloqueante ahora; manual E2E con screenshots cumple DoD).

### Reglas anti-regresión

- Cualquier hallazgo operativo documentado en `plan.md §N.M` debe tener al menos un test que lo cubra antes de cerrar la versión que lo introduce.
- Coverage mínimo por feature: 80% en líneas de código backend de lógica de negocio (excluye boilerplate de framework). Frontend: no se exige cobertura porcentual en v0.1.0 — sí se exige tests para todas las funciones puras enumeradas en Capa 1.

## Consecuencias

### Positivas

- Bugs algorítmicos se atrapan en pre-commit / CI, no en E2E manual.
- La spec se vuelve más rigurosa: golden data en §1.1 ya obliga a tener input/output exacto antes de implementar.
- Refactors seguros: cambiar regex, formatter o algoritmo no rompe nada silenciosamente.

### Negativas

- Costo de escritura de tests por adelantado en cada feature.
- Setup inicial de Playwright (~1 día de fricción) cuando arranquemos feature 5.

### Aceptamos

- Que la cobertura E2E manual sigue siendo válida para v0.1.0 (no retro de Playwright a `gestion-pdfs`).
- Que tests tibios existentes en el repo se reemplazan progresivamente, no se reescriben todos de golpe.

## Implicaciones en docs

- `.github/copilot-instructions.md §7` ya menciona el skill `tdd` — se mantiene.
- `gestion-pdfs/plan.md §2.6.9` documenta D19 como el primer bug atrapado por TDD honesta — sirve de ejemplo.
- Próximas specs (`analisis-pdf-bcp-visa` en adelante) **deben** seguir esta ADR como `depends_on: [adr-002]`.

## Referencias

- `FEATURES/gestion-pdfs/plan.md §2.6.6 A` (D13).
- `FEATURES/gestion-pdfs/plan.md §2.6.6 B` (D14).
- `FEATURES/gestion-pdfs/plan.md §2.6.8` (D18).
- `FEATURES/gestion-pdfs/plan.md §2.6.9` (D19, el primer bug atrapado por TDD).
- `.github/copilot-instructions.md §1.1` (golden data en spec) + `§7` (skill tdd).

---
investigation: categorizer-v2-prompt-impact
artifact: investigation
version: 0.2.0
status: completed
date: 2026-05-16
target_feature: analisis-pdf-bcp-visa@0.1.3
related_features:
  - observability-and-error-handling@0.1.0
related_adrs:
  - ADR-004
recommendation: MINOR — feature bump a `analisis-pdf-bcp-visa@0.1.4` en 2 PRs secuenciales
supersedes: v0.1.0 (informe previo con premisa errónea sobre rename de archivos)
---

# Investigación SDD — Impacto del nuevo system prompt optimizado del Categorizer

> **Esta versión 0.2.0 reemplaza el informe v0.1.0** que asumía que `prompts/categorizer_v1.md` contenía el v2 por accidente y que existía `categorizer_v1 copy.md`. El usuario ya hizo el rename limpio antes de esta investigación. **Estado real verificado 2026-05-16**: `categorizer_v1.md` = v1 original (96 lines, header v0.1.0), `categorizer_v2.md` = nuevo (644 lines, header v0.2.0). `categorizer.py` sigue apuntando a v1 — baseline sana, **suite 12 passed / 96% cov**.

## 1. Contexto

Se propone adoptar `prompts/categorizer_v2.md` (644 líneas, ya en disco como archivo separado) reemplazando `prompts/categorizer_v1.md` (96 líneas, todavía activo). El v2 introduce:

- Output con `location: {city, district}` (no `city` plano).
- Output con `confidence: 0.0..1.0` por item.
- Reglas explícitas de precedencia (PAGO → prefix BCP → exact alias → known chain → semántica → Otros).
- Política anti-Otros más estricta y formal.
- Distinción explícita ciudad vs distrito.
- Determinismo + anti-hallucination como secciones dedicadas.
- Confidence scoring escalonado (0.95-1.00 / 0.80-0.94 / 0.60-0.79 / <0.60 → Otros).
- **Contrato de entrada distinto** (ver §3 nuevo hallazgo).

El v2 se mantiene en disco como archivo nuevo. **No hay desorden de filenames** — el setup actual es válido para evaluar v2 sin tocar producción.

## 2. Resumen ejecutivo

| Dimensión | Veredicto |
|---|---|
| Output shape externo (`Transaction` API/UI/JSONB) | **NO cambia** si se aplana `location.city → city` en parser y se descartan `district`/`confidence`. |
| Modelo `Transaction` Pydantic | NO necesita cambio en 0.1.4 (D-inv-1: aplanar). |
| Parser `_CategorizerItem` | **DEBE cambiar** para aceptar shape v2 sin romper v1. |
| Contrato de **entrada** al LLM (`_build_user_payload`) | **DESALINEADO** con v2 (no envía `fecha`, sí envía `currency`, `monto` como string). **Bug de adopción**. |
| `PROMPT_VERSION` | **DEBE bumpearse** a `"v2"` → invalida checkpoints D2 correctamente (workflow.py:102). |
| Persistencia JSONB `monthly_analyses.payload` | Backward-compat: viejos vigentes; nuevos NO añaden campos (aplanado). |
| Frontend `TransactionsList` | NO se rompe (consume `tx.city`). |
| Eval golden 31 tx | Compatible con aplanado. F1 v2 NO MEDIDO (requiere Foundry vivo). |
| `CategorizerError(RuntimeError)` | **Migración obligatoria** a taxonomía AppError (deuda ADR-004). |
| `except Exception → str(exc)` línea 246 | **Bug ADR-004** — debe usar `classify_foundry_exception`. |
| `_normalize_to_enum` fallback silencioso a Otros | **Deuda observabilidad** — emitir `warning event_code="categorizer.unknown_l1_fallback"`. |

**Recomendación**: **MINOR** — bump `analisis-pdf-bcp-visa@0.1.3 → 0.1.4` en **2 PRs secuenciales**:

1. **PR A** — Migration `CategorizerError → AppError` + sanitización leaks + alineación `_build_user_payload` (cierre H-inv-1). Sin tocar prompt. **No requiere F1 measurement**.
2. **PR B** — Prompt v2 adoption + parser backward-compat (acepta v1 y v2). Bump `PROMPT_VERSION=v2`. **Bloqueado por gating F1 ≥ 0.95**.

**Diferido a v0.2.0**: persistencia de `district` + `confidence`, separación knowledge base en YAML, UI consume district.

---

## 3. Hallazgo nuevo (no estaba en informe v0.1.0)

### H-inv-1: contrato de **entrada** del LLM también diverge entre v1 y v2

El v2 prompt declara en §Entrada (líneas 48-62):

```json
{
  "index": 0,
  "descripcion": "...",
  "monto": 0,
  "fecha": "YYYY-MM-DD",
  "tipo_operacion": "CONSUMO" | "PAGO"
}
```

El código actual (`categorizer.py::_build_user_payload`, L72-84) envía:

```python
{
    "index": i,
    "descripcion": tx.descripcion,
    "tipo_operacion": tx.tipo_operacion,
    "monto": str(tx.monto),       # ← string, no número
    "currency": tx.currency,      # ← campo extra
}
# NO envía "fecha"
```

| Campo | v2 prompt espera | Código envía | Riesgo |
|---|---|---|---|
| `fecha` | Sí (`YYYY-MM-DD`) | **No** | LLM v2 puede inventar fecha o no usar contexto temporal. Bajo en categorización, alto para reglas futuras tipo "subscripción mensual recurrente". |
| `monto` | numérico | string `"52.30"` | LLM tolera string pero rompe determinismo y reglas tipo "PAGO con monto exacto del total". |
| `currency` | NO mencionado | Sí (`"PEN"`/`"USD"`) | Ignorado por el prompt o usado para inferir merchant internacional. No documentado → consistencia silenciosamente afectada. |

**Acción obligatoria en PR A** (o muy tarde en PR B): alinear `_build_user_payload` al contrato v2. Implementar **selector por `PROMPT_VERSION`** para preservar v1 mientras se valida v2:

```python
def _build_user_payload(transactions, prompt_version=PROMPT_VERSION):
    if prompt_version == "v2":
        items = [{"index": i, "descripcion": tx.descripcion,
                  "monto": float(tx.monto),
                  "fecha": tx.fecha_consumo.isoformat(),
                  "tipo_operacion": tx.tipo_operacion}
                 for i, tx in enumerate(transactions)]
    else:
        items = [{"index": i, "descripcion": tx.descripcion,
                  "tipo_operacion": tx.tipo_operacion,
                  "monto": str(tx.monto), "currency": tx.currency}
                 for i, tx in enumerate(transactions)]
    return json.dumps({"transactions": items}, ensure_ascii=False)
```

**Decisión D-inv-7 (nueva)**: alinear payload de entrada al v2 prompt (no degradar el prompt para adaptarlo al código).

---

## 4. Matriz de impacto por componente

| Componente | Cambio | Severidad | Bump | PR | Notas |
|---|---|---|---|---|---|
| `categorizer.py::PROMPT_VERSION` | `"v1"` → `"v2"` | obligatorio | MINOR | B | Activa re-ejecución (workflow.py:102). |
| `categorizer.py::PROMPT_PATH` | `categorizer_v1.md` → `categorizer_v2.md` | obligatorio | MINOR | B | v1 se mantiene en disco (D-inv-5). |
| `categorizer.py::_build_user_payload` | Selector v1/v2 (H-inv-1) | **obligatorio** | MINOR | A | Alinea contrato entrada al v2. |
| `categorizer.py::_CategorizerItem` | + `location`, `confidence`, `model_validator` flatten | obligatorio | MINOR | B | Parser backward-compat v1+v2. |
| `categorizer.py::_parse_response` | Descartar `district`/`confidence`. Log histogram confidence. | obligatorio | MINOR | B | |
| `categorizer.py::CategorizerError(RuntimeError)` | Eliminar; reemplazar por `BusinessRuleError`/`ConfigError`/`classify_foundry_exception` | obligatorio | MINOR | A | Q8 mapeo. |
| `_load_system_prompt` L68 | `ConfigError("categorizer prompt missing")` SIN path | obligatorio | MINOR | A | Leak fix. |
| `_extract_json` L107/L111 | `BusinessRuleError(...)` SIN snippet. Log con `body_length`. | obligatorio | MINOR | A | PII fix. |
| `_normalize_to_enum` L149 | Eliminar raise (único caller tiene fallback) | obligatorio | MINOR | A | |
| `_normalize_to_enum` fallback L174-176 | + warning structured + strict mode opt-in env var | obligatorio | MINOR | A | D-inv-3. |
| `_parse_response` L179 | `BusinessRuleError(...)` + log `validation_errors_count` | obligatorio | MINOR | A | |
| `_parse_response` L184 | `BusinessRuleError(...)` + log `missing_count` (no lista) | obligatorio | MINOR | A | |
| `categorize_transactions` L246 `except Exception` | `classify_foundry_exception(exc)` + noqa | obligatorio | MINOR | A | Bug crítico ADR-004 AC8. |
| `categorize_transactions` L251 no text | `BusinessRuleError(...)` + log `response_type` | obligatorio | MINOR | A | |
| `models.py::Transaction` | **Sin cambio en 0.1.4** | ninguno | — | — | D-inv-1: aplanar. |
| `models.py::CategoriaL1` | **Sin cambio** | ninguno | — | — | 13 valores idénticos en v2. ✓ |
| `app/analysis/workflow.py` | Sin cambio de código | — | — | — | Import dinámico ya correcto. |
| `app/analysis/repository.py` | Sin cambio | — | — | — | JSONB tolera. |
| `alembic/009_monthly_analyses.py` | Sin cambio | — | — | — | No requiere migration. |
| `frontend/.../transactions-list-widget.component.ts` | Sin cambio | — | — | — | UI district diferido v0.2.0. |
| `tests/unit/workflows/test_categorizer.py` | 4 `pytest.raises` actualizados + tests anti-leak + tests parser v2 + test payload v2 | obligatorio | MINOR | A+B | |
| `tests/unit/workflows/test_categorizer_eval.py` | Sin cambio funcional, ejecutar con v2 | gating | — | B | Bloqueante. |
| `tests/unit/workflows/test_categorizer_regression.py` | NUEVO Q13 | obligatorio | MINOR | B | Marker `eval_llm`. |
| `FEATURES/analisis-pdf-bcp-visa/spec.md` | Bump `0.1.0` → `0.1.1` (PATCH) | opcional | PATCH | A+B | |
| `FEATURES/analisis-pdf-bcp-visa/plan.md` | Bump `0.1.3` → `0.1.4` | obligatorio | MINOR | A+B | |
| `FEATURES/analisis-pdf-bcp-visa/tasks.md` | Bump `0.1.0` → `0.1.2` | obligatorio | MINOR | A+B | |
| `FEATURES/analisis-pdf-bcp-visa/CHANGELOG.md` | Sección `0.1.4` | obligatorio | — | post-SHIP | |
| `FEATURES/analisis-pdf-bcp-visa/versions/v0.1.4/` | Snapshot inmutable | obligatorio | — | post-SHIP | |
| `FEATURES/analisis-pdf-bcp-visa/fixtures/categorizer_prompt_cases.json` | NUEVO | obligatorio | — | B | Q13. |
| `CONTEXT.md` | Fila `0.1.3` → `0.1.4` | mecánico | — | post-SHIP | |
| `ADR-004` | Sin cambio | — | — | — | |
| `FEATURES/observability-and-error-handling/spec.md` | Sin cambio | — | — | — | |

---

## 5. Respuestas detalladas a las 15 preguntas

### Q1. ¿El nuevo output shape es compatible con `_CategorizerItem`?

**No** directamente. Shape actual:

```python
class _CategorizerItem(BaseModel):
    index: int
    merchant_normalized: str = Field(min_length=1, max_length=60)
    city: str | None = None
    categoria_l1: CategoriaL1
    categoria_l2: str = Field(min_length=1, max_length=40)
```

v2 devuelve `location: {city, district}` + `confidence`. **Verificación importante**: `_CategorizerItem` NO declara `model_config = ConfigDict(extra="forbid")` → Pydantic v2 **ignora silenciosamente** los campos extra. Entonces el parser **acepta** la respuesta v2 pero **pierde city completamente** (queda `None` para todas las tx, perdiendo la info de `location.city`).

Esto es **peor que un crash** — es degradación silenciosa.

**Recomendación**: opción (b) parser backward-compat explícito (`_CategorizerLocation` + extender `_CategorizerItem` con `location`/`confidence` + `model_validator(mode="after")` que aplana `location.city → city` si city es None).

### Q2. ¿`Transaction` soporta `district` y `confidence`?

**No**. Verificado en models.py:87-93. Análisis de impacto si se añadieran (defaults `None`):
- JSONB payload: Pydantic con defaults tolera ausencia. No requiere migration.
- Frontend: solo consume `merchant_normalized, categoria_l1, categoria_l2, city, fecha_consumo, tipo_operacion`. Invisible hasta que UI lo consuma.
- Ground truth: NO tiene district. Habría que re-curar 31 tx o aplanar en aserto.
- Eval F1: usa solo categoria_l1. No afectado.

**Decisión D-inv-1**: aplanar en PR B. YAGNI — no persistir campos que ninguna feature consume. Diferir multi-campo a v0.2.0.

### Q3. ¿Cambiar el prompt requiere bump de `PROMPT_VERSION`?

**Sí, obligatorio**. Verificado `app/analysis/workflow.py:102`:

```python
if step.get("prompt_version") != current_prompt_version:
    # invalida checkpoint → re-ejecuta el nodo
```

Side-effect:
- `status=completed` con v1: NO se re-ejecuta auto (payload viejo sigue válido).
- `status=failed` en retry: se invalida → re-ejecuta con v2. ✓
- `status=pending`: ejecuta directamente con v2. ✓

**Sugerencia diferida v0.2.0** (no bloqueante): endpoint `POST /analysis/{pdf_id}/recategorize` para forzar re-ejecución del categorizer sin perder extractor.

### Q4. ¿El cambio rompe el eval golden de 31 tx?

**Solo medible con Foundry real**. Plan obligatorio antes de mergear PR B:

1. `uv run pytest -m eval_llm tests/unit/workflows/test_categorizer_eval.py -v` con v1 → F1_v1 baseline.
2. Switchear a v2 temporal + payload alineado → F1_v2.
3. **Gating**:
   - F1_v2 ≥ 0.95 absoluto.
   - F1_v2 ≥ F1_v1 − 0.02 (regression budget).
   - Regression suite Q13 100% en casos críticos.
4. Si falla → NO mergear. Iterar v2 (sacar knowledge base = D-inv-2) o postergar.
5. Diff por-tx adjunto a evidence.

**Casos críticos** (del ground truth):

| Caso | Tx índices | Razón |
|---|---|---|
| Metro (MFA*) | 0, 5, 9, 12, 13, 20, 26 | Regla prefix literal del spec. |
| IZI*CHORRISALUD | 7 | Gateway → merchant real. v2 L398-414. |
| IKF 978 → KFC | 25 | Regla idiomática. v2 L418-432. |
| HOSP LA SOLIDARIDAD vs SISOL | 14, 15, 16, 19 | Salud/Consulta médica consistente. |
| PAGO BANCA MOVIL | 3, 28 | Regla absoluta `PAGO → Cargos bancarios/Pago tarjeta`. |
| APPLE.COM/BILL | 27, 29 | Suscripciones, NO Compras. |
| AIRBNB | 30 | Viajes/Alojamiento. |
| GALAX MARKET | 1, 11, 21, 22, 24 | Bodega NO Supermercado. |

### Q5. ¿v2 reduce errores benchmark Febrero?

**No medido** — fixture Febrero no existe. Crear `FEATURES/analisis-pdf-bcp-visa/fixtures/categorizer_benchmark_febrero.json`.

- **`RIMAC REC VH USD`**: v2 menciona `Cargos bancarios/Seguro` (L228) pero NO menciona RIMAC explícitamente. LLM puede inferirlo si reconoce RIMAC como aseguradora peruana, pero sin alias explícito el determinismo no está garantizado. → **D-inv-6 cerrada** (decisión humana, sesión de grilling 2026-05-17, `plan@0.1.5 §7.11`): `RIMAC REC VH USD` → `categoria_l1="Hogar y servicios"`, `categoria_l2="Seguro"`. Razón: Rímac es proveedor externo (aseguradora), no cargo propio del banco. `Cargos bancarios/Seguro` queda reservado para seguros emitidos por BCP (desgravamen, seguro de tarjeta, comisión, interés). En `0.1.4` se mantiene L2 = `Seguro` (no `Seguro vehicular`) para evitar fragmentación. `Seguro vehicular` como L2 específica se difiere a `v0.2.0` si se decide ampliar taxonomía.
- **`VIA MIX`**: ambiguo. Si VIA = peaje (Vías de Lima) → Transporte/Peaje. Si no → Otros. Requiere data cliente.

### Q6. ¿El prompt mezcla demasiada knowledge base?

**Sí**. v2 = 644 líneas mezclando policy + knowledge BCP + aliases globales + heurísticas + rúbricas confidence.

**Recomendación D-inv-2** — diferir a v0.2.0: separar en `prompts/categorizer_v3.md` (policy) + `prompts/knowledge/*.yaml` (rules/aliases/chains/overrides versionados).

Para 0.1.4: NO scope. Documentar en plan H3.3 como deuda planificada.

### Q7. ¿`_parse_response` tolera demasiado?

**Sí en 3 lugares**:

1. `_extract_json` fallback regex `_JSON_BLOCK_RE` (L96-111): DEBE loguear warning cuando se usa. Métrica `categorizer.response_required_regex_extraction` — si >1% el prompt v2 falla Regla 1 (JSON puro).
2. `_parse_response` lista directa sin `items` (L162-164): warning `event_code="categorizer.response_missing_items_key"`.
3. `_normalize_to_enum` silent → Otros (L174-176): **D-inv-3** — runtime tolerante + warning + strict mode opt-in (`CATEGORIZER_STRICT_ENUM=true`) para CI/eval.

### Q8. ¿`CategorizerError` debe migrar a `AppError`?

**Sí, obligatorio**. Mapeo (8 sitios):

| Sitio | Actual | Nuevo | Razón |
|---|---|---|---|
| `_load_system_prompt` L68 | `CategorizerError(f"...{PROMPT_PATH}")` | `ConfigError("categorizer prompt missing")` | Deployment bug + path leak. |
| `_extract_json` L107 | `CategorizerError(f"...{text[:200]!r}")` | `BusinessRuleError("LLM response is not valid JSON", error_code="categorizer.invalid_response_shape")` | LLM contract violation + PII en snippet. |
| `_extract_json` L111 | `CategorizerError(f"JSON inválido: {exc}")` | Mismo | `{exc}` puede leak. |
| `_normalize_to_enum` L149 | `CategorizerError(...)` | **Eliminar raise** (sin caller útil) | Cero callers externos. |
| `_parse_response` L179 | `CategorizerError(f"...{exc}")` | `BusinessRuleError("LLM response shape invalid", error_code="...")` + log warning `validation_errors_count` | |
| `_parse_response` L184 | `CategorizerError(f"...{missing}")` | `BusinessRuleError("LLM response missing transaction indices", error_code="categorizer.response_missing_indices")` + log warning `missing_count` (no lista) | |
| `categorize_transactions` L246 | `CategorizerError(f"foundry...{exc}")` | `raise classify_foundry_exception(exc) from exc` + `# noqa: BLE001` + log critical `event_code="categorizer.foundry_call_failed"` `exc_info=True` | **Bug crítico**. |
| `categorize_transactions` L251 | `CategorizerError(f"...{type(response).__name__}")` | `BusinessRuleError("LLM response has no usable text", error_code="categorizer.response_no_text")` + log warning `response_type` | |

`CategorizerError(RuntimeError)` se elimina. Tests actualizan 4 `pytest.raises(CategorizerError, ...)` + añaden tests anti-leak + tests event_code.

### Q9. ¿El código filtra info sensible?

**Sí, 4 leaks confirmados**:

1. L68 `f"...{PROMPT_PATH}"` — filesystem path.
2. L107 `f"...: {text[:200]!r}"` — LLM response snippet con PII (descripciones del usuario).
3. L247 `f"foundry...{exc}"` — Azure exceptions con URLs/request_id/tokens. **Prohibido ADR-004 §6**.
4. L251 `f"...{type(response).__name__}"` — internals leak (severidad baja).

Todos cubiertos por Q8.

### Q10. ¿Preservar `city` por compatibilidad?

**Sí, aplanar en PR B**. Frontend ya consume `tx.city`, ground truth tiene city plano, JSONB tiene city. **Pérdida documentada**: `district` se descarta en 0.1.4 (D-inv-1). Cuando v0.2.0 añada district, análisis re-corridos lo ganan.

**Alternativa rechazada**: concatenar `f"{city}, {district}"`. Corrompe semántica.

### Q11. ¿Agregar `confidence` al dominio?

**Diferir a v0.2.0**. LLM confidence está mal calibrada notoriamente. Persistirla sin UI/dashboards es ruido. Si v0.2.0 añade Normalizer/PatternDetector, confidence puede ser recomputada con métodos propios.

**Acción 0.1.4**: aceptar en `_CategorizerItem` (parser tolera) pero descartar antes de Transaction. Log `event_code="categorizer.confidence_observed"` con histograma de buckets para data antes de decidir v0.2.0.

### Q12. ¿v2 cambia categorías L1/L2?

**L1: NO** — los 13 valores v2 §Taxonomía L1 (L157-169) son idénticos al enum actual (models.py:72-84).

**L2: introduce valores no listados en v1** (`Mercado`, `Taxi`, `Gasolina`, `Peaje`, `Parking`). `categoria_l2` es string libre max 40 chars — cualquier valor pasa.

**Riesgo**: `Seguro vehicular` no canónico (v2 lista `Seguro` genérico) → fragmentación dashboards.

**Decisión D-inv-4**: NO convertir a enum. Spec aclara L2 = "recomendado, no exigido". Validar en eval cardinalidad de L2 nuevos ≤ 5 (regression budget).

### Q13. ¿Debe existir regression prompts suite?

**Sí, obligatoria PR B**. `FEATURES/analisis-pdf-bcp-visa/fixtures/categorizer_prompt_cases.json` con ~15 casos críticos (Metro variantes, PVEA, IZI, IKF, Apple, Netflix, Airbnb, Smart Fit, GALAX, PAGO BCP, RIMAC, VIA MIX, unknown).

Test `tests/unit/workflows/test_categorizer_regression.py` (marker `eval_llm`, opt-in). PR B no mergea si caso `expected.l1` falla. Casos con `expected_pending_*` → warning hasta resolver.

### Q14. ¿PATCH, MINOR o v0.2.0?

**MINOR**. Bump `0.1.3 → 0.1.4`.

Criterios SDD §11:
- ¿Cambio interno sin contrato? No — `PROMPT_VERSION` persistido y comparado.
- ¿Nuevo comportamiento retrocompatible? Sí — análisis viejos vigentes; nuevos usan v2.
- ¿Cambio contrato externo? No (aplanado).

→ MINOR.

NO PATCH: `CategorizerError → AppError subclass` es cambio de excepción pública + bump `PROMPT_VERSION` observable + alineación payload entrada.

NO v0.2.0: no combina con Normalizer/PatternDetector/Advisor, no agrega campos persistidos, no cambia API HTTP.

### Q15. Plan de rollout seguro

```
0. Pre-flight verificación (ya hecha 2026-05-16):
   ✓ prompts/categorizer_v1.md = v1 original (96 lines)
   ✓ prompts/categorizer_v2.md = v2 nuevo (644 lines)
   ✓ categorizer.py apunta a v1, suite 12 passed / 96% cov.

1. PR A — AppError migration + payload alignment (sin tocar prompt):
   1.1 TDD RED: refactor test_categorizer.py
       - 4 pytest.raises por excepciones tipadas.
       - 3 tests anti-leak.
       - test event_code structured (structlog.testing.capture_logs).
       - test strict_mode env var.
       - test mutation conceptual: revertir classify_foundry_exception → FAIL.
       - test_v2_payload_includes_fecha_and_numeric_monto (H-inv-1).
       - test_v1_payload_unchanged.
   1.2 GREEN: refactor categorizer.py per mapeo Q8 + selector _build_user_payload (H-inv-1).
   1.3 Coverage gate 100% del módulo (cerrar 4 missing actuales).
   1.4 Suite full backend verde.
   1.5 Ruff verde (BLE001 inline noqa con razón).
   1.6 grep `CategorizerError` = 0.
   1.7 Bump tasks 0.1.0 → 0.1.1, plan 0.1.3 → 0.1.4-rc1.
   1.8 Commit + push.

2. Baseline F1 (manual, requiere Foundry):
   2.1 pytest -m eval_llm con v1 → F1_v1 baseline en evidencias/0.1.4/f1_v1_baseline.txt.

3. PR B — Prompt v2 adoption + parser backward-compat:
   3.1 TDD RED: tests parser v1+v2, district discarded, confidence logged.
   3.2 GREEN:
       - _CategorizerLocation + extender _CategorizerItem + model_validator (Q1).
       - PROMPT_VERSION = "v2", PROMPT_PATH = categorizer_v2.md.
       - Crear regression suite Q13 fixture + test.
       - Log "categorizer.confidence_observed" histogram.
   3.3 Eval LLM Foundry (gating):
       a. F1_v2 >= 0.95 absoluto.
       b. F1_v2 >= F1_v1 - 0.02.
       c. Regression suite Q13 100% en casos críticos.
       Si falla → NO mergear.
   3.4 Suite verde + coverage + ruff.
   3.5 Bump plan 0.1.4-rc1 → 0.1.4, tasks 0.1.1 → 0.1.2.
   3.6 Commit + push.

4. SHIP 0.1.4:
   4.1 feature.yaml implemented → verified → released.
   4.2 CHANGELOG sección 0.1.4 (PR A + PR B + D-inv-1..7 + H-inv-1 + F1).
   4.3 Snapshot versions/v0.1.4/ + manifest.yaml + SHA fingerprints.
   4.4 CONTEXT.md fila 0.1.3 → 0.1.4.

5. Post-SHIP monitoring (primer mes):
   - event_code="categorizer.unknown_l1_fallback" (objetivo: ≈0%).
   - event_code="categorizer.response_required_regex_extraction" (objetivo: <1%).
   - event_code="categorizer.confidence_observed" histogram → decidir v0.2.0 persiste confidence.
   - event_code="categorizer.foundry_call_failed" → tasa Transient vs Config.
```

**Rollback**: revertir `PROMPT_VERSION`, `PROMPT_PATH`, `_build_user_payload` en hotfix. Checkpoints v2 generados durante rollout NO se auto-invalidan (orquestador compara igualdad) → purga manual SQL `DELETE FROM monthly_analyses WHERE prompt_versions->>'categorizer' = 'v2'`. Razón adicional para **preservar v1 en disco** (D-inv-5).

---

## 6. Riesgos identificados

| # | Riesgo | Probabilidad | Mitigación |
|---|---|---|---|
| R1 | F1_v2 < F1_v1 | Media | Gating PR B + rollback documentado. |
| R2 | L2 nuevos fragmentan dashboards | Media | Spec L2 libre + budget ≤ 5 nuevos no listados. |
| R3 | confidence mal calibrada | Alta | NO persistir 0.1.4. Solo log. |
| R4 | Bump PROMPT_VERSION dispara re-ejecuciones | Baja | Solo retries de `failed`. Costo acotado. |
| R5 | Migration CategorizerError rompe downstream | Nula | Grep confirma 0 downstream. ✓ |
| R6 | `classify_foundry_exception` no cubre todos los tipos Foundry | Baja | Catch-all `except Exception` con noqa sigue último recurso. |
| R7 | Backward-compat análisis pre-v0.1.4 | Nula | Defaults `None`. |
| R8 (NUEVO) | **H-inv-1**: payload de entrada desalineado degrada F1 v2 | Alta | PR A incluye alineación. Test específico bloqueante. |
| R9 (NUEVO) | v2 es 6.7× más grande (644 vs 96 líneas) → mayor token cost por call | Baja-Media | Cost actual no es bottleneck. D-inv-2 lo mitiga en v0.2.0. Cuantificar post-SHIP. |
| R10 (NUEVO) | v2 prompt menciona "GPT-5.5-mini deterministic mode" (L6) — deployment actual es gpt-5.4-mini | Media | Verificar `model_deployment`. Si difiere, calidad puede variar. Documentar evidencia PR B. |

---

## 7. Decisiones de investigación propuestas

| ID | Decisión | Justificación | Estado |
|---|---|---|---|
| D-inv-1 | Aplanar `location.city → city`; descartar `district`+`confidence` en `Transaction` 0.1.4. | YAGNI. Diferir a v0.2.0 cuando Normalizer/PatternDetector consuman. | propuesta |
| D-inv-2 | Separar knowledge base del prompt en v0.2.0 (YAML versionados). | Reduce token cost, knowledge testeable, evita prompt monolítico. | propuesta |
| D-inv-3 | `_normalize_to_enum` runtime tolerante + warning structured + strict mode opt-in env var. | Cero-deuda + observabilidad sin sacrificar UX. | propuesta |
| D-inv-4 | `categoria_l2` permanece string libre max 40. Spec aclara convenciones "recomendadas". | Cambiar a enum sería MAJOR + restringe extensibilidad. | propuesta |
| D-inv-5 | Preservar `categorizer_v1.md` en disco post-rollout v2. | Rollback + auditoría histórica. | propuesta |
| D-inv-6 | **CERRADA (2026-05-17, plan@0.1.5 §7.11)**: `RIMAC REC VH USD` → `categoria_l1="Hogar y servicios"`, `categoria_l2="Seguro"`. NO `Cargos bancarios/Seguro` (reservado para cargos propios del banco: desgravamen, seguro de tarjeta, comisión, interés). `Seguro vehicular` como L2 específica se difiere a `v0.2.0`. | Rímac es proveedor externo (aseguradora), no cargo propio del banco. Mantener L2=`Seguro` en 0.1.4 evita fragmentación de taxonomía. | **cerrada** |
| D-inv-7 (NUEVA) | Alinear `_build_user_payload` al contrato v2 (`fecha`, `monto` numérico, sin `currency`). Selector por `PROMPT_VERSION`. | H-inv-1. Sin alineación, F1 v2 degradará. | propuesta |

---

## 8. Lista de cambios de código (ordenada)

### PR A — AppError migration + sanitización + payload alignment

1. **`backend/src/workflows/monthly_analysis/categorizer.py`**:
   - Eliminar `class CategorizerError(RuntimeError)` (L42-43).
   - Imports: `from framework.errors import BusinessRuleError, ConfigError` + `from framework.foundry.errors import classify_foundry_exception` + `import structlog` + `import os`.
   - `_load_system_prompt` L66-69: log critical `event_code="categorizer.prompt_missing"` antes. `raise ConfigError("categorizer prompt missing")`.
   - `_extract_json` L96-111: `raise BusinessRuleError("LLM response is not valid JSON", error_code="categorizer.invalid_response_shape")`. Log warning `body_length=len(text)`, `event_code="categorizer.json_extract_failed"`.
   - `_normalize_to_enum` L149: eliminar `raise` final.
   - `_normalize_to_enum` L174-176: log warning `event_code="categorizer.unknown_l1_fallback"`, `raw_l1=str(item.get("categoria_l1"))[:32]`, `error_type=type(exc).__name__`. Mantener fallback Otros. Si `os.getenv("CATEGORIZER_STRICT_ENUM") == "true"`: `raise BusinessRuleError(...)`.
   - `_parse_response` L177-179: `raise BusinessRuleError("LLM response shape invalid", error_code="categorizer.invalid_response_shape")` + log warning `validation_errors_count=len(exc.errors())`.
   - `_parse_response` L182-187: `raise BusinessRuleError("LLM response missing transaction indices", error_code="categorizer.response_missing_indices")` + log warning `missing_count=len(missing)`, `total_count=len(raw_transactions)`.
   - `categorize_transactions` L244-247: `try: response = await client.get_response(...) except Exception as exc:  # noqa: BLE001 - foundry SDK boundary; classify_foundry_exception delega a taxonomía` → log critical `event_code="categorizer.foundry_call_failed"` `exc_info=True` `model_deployment=...` → `raise classify_foundry_exception(exc) from exc`.
   - `categorize_transactions` L249-253: `raise BusinessRuleError("LLM response has no usable text", error_code="categorizer.response_no_text")` + log warning `response_type=type(response).__name__`.
   - Docstring class: `Raises: BusinessRuleError, ConfigError, FoundryRateLimitError, FoundryUnavailableError, FoundryAuthError`.
   - **Refactor `_build_user_payload` con selector v1/v2 (H-inv-1)**:
     ```python
     def _build_user_payload(transactions, prompt_version=PROMPT_VERSION):
         if prompt_version == "v2":
             items = [{"index": i, "descripcion": tx.descripcion,
                       "monto": float(tx.monto),
                       "fecha": tx.fecha_consumo.isoformat(),
                       "tipo_operacion": tx.tipo_operacion}
                      for i, tx in enumerate(transactions)]
         else:
             items = [{"index": i, "descripcion": tx.descripcion,
                       "tipo_operacion": tx.tipo_operacion,
                       "monto": str(tx.monto), "currency": tx.currency}
                      for i, tx in enumerate(transactions)]
         return json.dumps({"transactions": items}, ensure_ascii=False)
     ```

2. **`backend/tests/unit/workflows/test_categorizer.py`**:
   - L29 import: reemplazar `CategorizerError` por `BusinessRuleError`, `ConfigError`, `FoundryUnavailableError`.
   - L260: `pytest.raises(BusinessRuleError, match="missing transaction indices")`.
   - L268: `pytest.raises(BusinessRuleError, match="not valid JSON")`.
   - L276: `pytest.raises(BusinessRuleError)`.
   - L288: `pytest.raises(FoundryUnavailableError)` (verificar tipo real de `classify_foundry_exception(RuntimeError("foundry 503"))`).
   - 3 tests anti-leak: `test_no_leak_foundry_exception_in_envelope`, `test_no_leak_filesystem_path_in_envelope`, `test_no_leak_llm_response_in_envelope` (descripción con DNI + nombre).
   - `test_event_code_emitted_on_unknown_l1` con `structlog.testing.capture_logs`.
   - `test_strict_mode_raises_business_rule_on_unknown_l1` con env var.
   - Test mutation conceptual (comentar `classify_foundry_exception` → FAIL).
   - **`test_v2_payload_includes_fecha_and_numeric_monto`** (H-inv-1).
   - **`test_v1_payload_unchanged_when_prompt_version_v1`**.

3. **`backend/pyproject.toml`**: sin cambio (BLE allowlist no añade entries; inline noqa con razón sustituye).

### PR B — Prompt v2 adoption + parser backward-compat

4. **`backend/src/workflows/monthly_analysis/prompts/categorizer_v2.md`**: ya en disco. Corregir línea 3 `Versión: v0.2.0` → `Versión: v2` (alineación con `PROMPT_VERSION`).

5. **`backend/src/workflows/monthly_analysis/prompts/categorizer_v1.md`**: ya en disco. NO se modifica.

6. **`backend/src/workflows/monthly_analysis/categorizer.py`** (cambios v2):
   - L38: `PROMPT_VERSION = "v2"`.
   - L39: `PROMPT_PATH = ... / "categorizer_v2.md"`.
   - Añadir `class _CategorizerLocation(BaseModel): city: str | None = None; district: str | None = None`.
   - Extender `_CategorizerItem` con `location`, `confidence`, `model_validator(mode="after")` que aplana.
   - `_parse_response`: tras construir Transactions, emitir `logger.info("categorizer.confidence_observed", bucket_counts={...}, total=...)`.

7. **`backend/tests/unit/workflows/test_categorizer.py`** (extender):
   - `test_parser_accepts_v1_shape_city_plano`.
   - `test_parser_accepts_v2_shape_location_object_flattens_city`.
   - `test_parser_v2_district_is_discarded` (introspect Transaction fields).
   - `test_parser_v2_confidence_is_logged_not_persisted`.

8. **`backend/tests/unit/workflows/test_categorizer_regression.py`** (NUEVO): marker `eval_llm`, parametrized sobre `categorizer_prompt_cases.json`.

9. **`backend/tests/unit/workflows/test_categorizer_eval.py`**: sin cambio funcional.

10. **`backend/src/app/analysis/workflow.py`**: sin cambio.

---

## 9. Lista de cambios de docs SDD

- `FEATURES/analisis-pdf-bcp-visa/feature.yaml` — bump `0.1.3 → 0.1.4`, artifacts plan/tasks, notes.
- `FEATURES/analisis-pdf-bcp-visa/spec.md` — bump `0.1.0 → 0.1.1` (PATCH).
- `FEATURES/analisis-pdf-bcp-visa/plan.md` — bump `0.1.3 → 0.1.4`: H3.2 + H3.3 + H-inv-1 + D-inv-1..7.
- `FEATURES/analisis-pdf-bcp-visa/tasks.md` — bump `0.1.0 → 0.1.2`: T4.x (PR A) + T5.x (PR B) con TDD checklist + criterio gating F1.
- `FEATURES/analisis-pdf-bcp-visa/CHANGELOG.md` — sección `0.1.4`.
- `FEATURES/analisis-pdf-bcp-visa/versions/v0.1.4/` — snapshot inmutable post-SHIP.
- `FEATURES/analisis-pdf-bcp-visa/fixtures/categorizer_prompt_cases.json` — NUEVO.
- `FEATURES/analisis-pdf-bcp-visa/evidencias/0.1.4/` — NUEVA carpeta.
- `CONTEXT.md` — fila `0.1.3 → 0.1.4` post-SHIP.
- ADR-004, observability spec: sin cambio.

---

## 10. Criterio de aceptación de esta investigación (checklist)

- [x] Matriz de impacto completa → §4 (33 componentes).
- [x] Decisión explícita: **MINOR — bump `0.1.3 → 0.1.4` en 2 PRs**.
- [x] Diff esperado de output documentado → Q1 + §3 H-inv-1.
- [ ] **F1 Enero v2 medido — PENDIENTE BLOQUEANTE**: requiere Foundry vivo.
- [ ] **Benchmark Febrero medido — PENDIENTE**: fixture no existe.
- [x] Lista cambios código → §8.
- [x] Lista cambios docs SDD → §9.
- [x] Riesgos backward compat → §6 (R1–R10).
- [x] No introducir nuevo prompt como default sin evidencia → PR B gating F1.
- [x] No dejar `CategorizerError(RuntimeError)` sin migrar → Q8 mapeo 8 sitios.
- [x] No dejar `except Exception as exc: ...{exc}` → L246 mapped a `classify_foundry_exception`.
- [x] No dejar shape nuevo sin decidir persistencia → D-inv-1 (aplanar, persistencia diferida v0.2.0).

---

## 11. Próximos pasos

1. **Decisión humana D-inv-6** (RIMAC categoría).
2. **Autorizar PR A** (deuda independiente, NO requiere F1).
3. **Ejecutar baseline F1 v1** y registrar en evidencias/0.1.4/.
4. **Crear fixture Febrero** — bloqueante Q5.
5. **Implementar PR A** con TDD.
6. **Ejecutar F1 v2** y comparar.
7. **Implementar PR B** si F1 OK.
8. **SHIP 0.1.4**.

---

## 12. Anexos

### A. Snapshot del estado actual (verificado 2026-05-16)

```
Suite categorizer:        12 passed (96% cov, miss: L68, L178-179, L251)
Suite full backend:       391 passed / 0 failed / 3 deselected
BLE allowlist framework:  0 entries
Files prompts:            categorizer_v1.md (96 lines, v0.1.0 original)
                          categorizer_v2.md (644 lines, v0.2.0 nuevo)
                          (no hay "copy" residual — rename ya hecho)
Modelo Transaction:       merchant_normalized, city, categoria_l1, categoria_l2
                          (+ campos heredados de RawTransaction)
                          NO tiene: district, confidence
PROMPT_VERSION actual:    "v1"
PROMPT_PATH actual:       categorizer_v1.md
CategorizerError:         RuntimeError subclass — NO en AppError taxonomy
Leaks confirmados:        L68 (path), L107 (LLM snippet 200 chars),
                          L247 (Foundry exc), L251 (response type)
classify_foundry_exception: existe en framework/foundry/errors.py
                            actualmente NO usado en categorizer
_build_user_payload:      envía {index, descripcion, tipo_operacion,
                          monto:str, currency} — desalineado con v2 (H-inv-1)
```

### B. Evidence files a generar en PR A/B

- `evidencias/0.1.4/pr_a_app_error_migration.txt`: pytest + cov 100% + ruff + grep `CategorizerError`=0 + grep `RuntimeError`=0 en categorizer.
- `evidencias/0.1.4/pr_b_prompt_v2_adoption.txt`: suite verde + parser backward-compat tests + F1_v1 vs F1_v2 + regression suite + diff por-tx v1/v2.
- `evidencias/0.1.4/f1_v1_baseline.txt`: pytest eval_llm con v1.
- `evidencias/0.1.4/f1_v2_run.txt`: pytest eval_llm con v2.
- `evidencias/0.1.4/diff_per_tx_v1_vs_v2.json`: 31 tx comparadas.
- `evidencias/0.1.4/sample_categorized_enero_v2.json`: output completo eval v2.
- `evidencias/0.1.4/h_inv_1_payload_alignment.txt`: diff `_build_user_payload` v1 vs v2 + tests.

### C. Cambios vs informe v0.1.0 (qué se corrigió en este rerun)

| Premisa anterior (errónea) | Premisa actualizada (verificada) |
|---|---|
| `categorizer_v1.md` contenía v2 por accidente | `categorizer_v1.md` = v1 original limpio. |
| `categorizer_v1 copy.md` existía como backup | NO existe — rename ya hecho. |
| Test suite estaba probablemente roto | Suite **12 passed / 96% cov** verificado. |
| Paso 1 rollout era "renombrar archivo" | Eliminado — paso 1 ahora es "PR A migration". |
| (no documentado) | **H-inv-1 NUEVO**: contrato de entrada al LLM diverge (fecha/currency/monto). |
| (no documentado) | **D-inv-7 NUEVO**: alinear `_build_user_payload` al contrato v2. |
| (no documentado) | **R8/R9/R10 NUEVOS**: H-inv-1 degrada F1, v2 6.7× más grande, v2 menciona gpt-5.5-mini. |
| Q1 hablaba de ValidationError | Q1 ahora aclara que Pydantic **ignora extras silenciosamente** sin `extra="forbid"` → `city → None` para todas las tx (degradación silenciosa peor que crash). |

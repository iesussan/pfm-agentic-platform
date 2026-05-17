---
feature: analisis-pdf-bcp-visa
artifact: tasks
version: 0.1.3
status: approved
depends_on:
  - spec@0.1.1
  - plan@0.1.5
  - auth-oauth@>=0.1.2
  - gestion-pdfs@>=0.1.0
  - observability-and-error-handling@>=0.1.0
supersedes: tasks@0.1.2
---

# Tasks — `analisis-pdf-bcp-visa@0.1.3`

Tareas accionables derivadas de `plan@0.1.0 §4` (capas T1–T5) más:
- **Capa 4 PR A** (`plan@0.1.4 §7.9`, done).
- **Capa PR-B** activación v2 + parser backward-compat (`plan@0.1.4 §7.10`, done como **candidate** — funcionalidad mergeada, runtime revertido a v1 por D-hard-3).
- **Capa PR-B-Hardening** (`plan@0.1.5 §7.11`, **activa**, bloquea SHIP 0.1.4).

Estados: `todo | in_progress | done | blocked | skipped`. Cada task referencia AC-N (`spec@0.1.1 §6.3`), D-N (`spec@0.1.1 §4`) o H-N (`plan@0.1.5 §7`).

> **Nota crítica (0.1.3)**: PR B funcional (TB.1..TB.9) está mergeado en
> `main` pero `PROMPT_VERSION` runtime fue revertido a `"v1"` en el commit
> `chore` 968c549 mientras la sub-fase **Capa PR-B-Hardening** evalúa el
> gate extendido `AC-18`. La re-activación de `PROMPT_VERSION="v2"` es
> la última task de la sub-fase, condicionada a que todos los gates
> pasen. Si fallan, las opciones del mandato son: (a) revertir PR B,
> (b) mover PR B a `0.1.5+`, (c) mantener v2 experimental.

## Capa 4 — PR A: AppError migration + sanitización + H-inv-1 (plan@0.1.4 §7.9)

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T4.1 | **Tests RED** — Reescribir `tests/unit/workflows/test_categorizer.py`: imports `BusinessRuleError`/`ConfigError`/`FoundryUnavailableError`/`ProgrammerError`; actualizar 4 `pytest.raises`; añadir 3 tests anti-leak (Foundry exc, LLM snippet PII, filesystem path); 3 tests structured logging (`structlog.testing.capture_logs` con `event_code`); 2 tests strict-mode (`CATEGORIZER_STRICT_ENUM`); 3 tests payload selector (H-inv-1 v1/v2/default). Fixture autouse para `cache_logger_on_first_use=False` y rebind del proxy. | H4.1, H4.2, ADR-004 §6 | done | `pytest tests/unit/workflows/test_categorizer.py` 16 fail → 25 pass tras GREEN |
| T4.2 | **Producción GREEN** — Refactor `src/workflows/monthly_analysis/categorizer.py`: eliminar `CategorizerError`; mapear 8 sitios a taxonomía AppError; sanitizar 4 leaks (paths, LLM snippet, str(exc) Foundry, response type); `_resolve_categoria_l1` helper con strict-mode; `_build_user_payload(transactions, prompt_version=PROMPT_VERSION)` con rama v2 lista (NO activada); usar `classify_foundry_exception` + fallback `ProgrammerError`; logging structured con `event_code`; `# noqa: BLE001` justificado en el boundary Foundry. | H4.1, H4.2 | done | tests verdes + cov 100% módulo (`pytest --cov` 116/116) |
| T4.3 | **Regression guards** — `grep -RIn "CategorizerError"` en `backend/src backend/tests` debe ser 0 (excepto docstring que documenta la eliminación). `grep -RIn "RuntimeError" backend/src/workflows/monthly_analysis` debe ser 0. Allowlist BLE de `framework/` sigue en cero entradas. | H4.1 | done | greps en `evidencias/0.1.4/pr_a_app_error_migration.txt` |
| T4.4 | **Full suite + ruff** — `uv run pytest tests/` verde (405 pass). `uv run ruff check src tests` sin nuevos errores frente al baseline previo (40 → 38 errores; PR A no añade y fixea 2). | — | done | `evidencias/0.1.4/pr_a_app_error_migration.txt` |
| T4.5 | **SDD bump** — `feature.yaml` 0.1.3 (released) → 0.1.4 (in_progress); `plan.md` 0.1.3 → 0.1.4-rc1 (draft) con §7.9 H4.1/H4.2; `tasks.md` 0.1.0 → 0.1.1; CHANGELOG `[Unreleased]` actualizado bajo `## [0.1.4] — PR A (unreleased)`. | — | done | front-matter actualizado |
| T4.6 | **Evidencia + commit** — `evidencias/0.1.4/pr_a_app_error_migration.txt` con pytest, cov, ruff, greps. Commit conventional `feat(analisis-pdf-bcp-visa): PR A — categorizer AppError migration + payload selector (H4.1, H4.2)`. NO activar `PROMPT_VERSION="v2"`. | H4.1, H4.2 | done | commit `52054cd` |

## Capa PR-B — Prompt v2 adoption + parser backward-compat + F1 gating (plan@0.1.4 §7.10)

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| TB.1 | **F1 v1 baseline measurement** — Crear `scripts/measure_categorizer_f1.py` (standalone, NO en producción) que invoca `categorize_transactions` real contra Foundry y emite F1 macro + accuracy + per-class + mismatches + distinct merchants. Correr contra `categorizer_ground_truth.json`. Capturar evidencia bloqueante. | H4.4, D-inv-7 | done | `evidencias/0.1.4/f1_v1_baseline.txt`: F1=1.000, Acc=1.000, L2=1.000, 0 mismatches, 18 merchants |
| TB.2 | **Tests RED PR B** — Añadir 5 tests parser backward-compat al final de `test_categorizer.py`: (1) `parser_accepts_v1_shape_city_plano`, (2) `parser_accepts_v2_shape_location_object_flattens_city`, (3) `parser_v2_district_is_discarded`, (4) `parser_v2_confidence_is_logged_not_persisted` (con `capture_logs` + buckets low/medium/high), (5) `parser_v2_with_explicit_city_takes_precedence_over_location`. Correr para RED. | H4.3, D-inv-1 | done | RED: 3 fail (flatten, district, confidence) + 2 pass (v1, precedence) |
| TB.3 | **Fix metadata v2 prompt** — `prompts/categorizer_v2.md` línea 3: `Versión: v0.2.0` → `Versión: v2` para alinear con `PROMPT_VERSION` constant. | H4.3 | done | diff línea 3 |
| TB.4 | **GREEN PR B** — `categorizer.py`: bump `PROMPT_VERSION="v2"`, `PROMPT_PATH=prompts/categorizer_v2.md`. Añadir `confidence: float | None = Field(default=None, ge=0.0, le=1.0)` a `_CategorizerItem`. Añadir `model_validator(mode="before") _flatten_location` que copia `location.city → city` cuando `city` plano no viene. Añadir log INFO `categorizer.confidence_observed` con buckets en `_parse_response`. Docstring del módulo actualizado con sección PR B. | H4.3, D-inv-1, D-inv-3 | done | 32 pass + cov 100% (134/134) |
| TB.5 | **F1 v2 candidate measurement + gating** — Re-correr `scripts/measure_categorizer_f1.py` con PROMPT_VERSION=v2. Verificar `F1_v2 ≥ 0.95` AND `F1_v2 ≥ F1_v1 − 0.02`. Capturar evidencia. | H4.4 | done | `evidencias/0.1.4/f1_v2_candidate.txt`: F1=1.000, Acc=1.000, L2=1.000, confidence buckets {high:30, med:1, low:0}. Gate: pasa (1.000 ≥ 0.95 ✓; 1.000 ≥ 0.980 ✓) |
| TB.6 | **Full suite + ruff PR B** — `uv run pytest tests/` (411 pass, 3 deselected). `uv run ruff check src/workflows/monthly_analysis/categorizer.py tests/unit/workflows/test_categorizer.py scripts/measure_categorizer_f1.py` clean. 0 errores nuevos PR B scope. | — | done | `evidencias/0.1.4/pr_b_v2_activation.txt` |
| TB.7 | **Regression guards PR B** — `grep "v1"` literal en `src tests` debe quedar solo en el test del payload selector v1 (controlado). Workflow downstream (`app/analysis/workflow.py`) usa `CATEGORIZER_PROMPT_VERSION` re-exportado (auto-actualiza). Smart retry checkpoint detecta `prompt_versions.categorizer` cambio y re-ejecuta categorizer. | H4.3 | done | grep en evidencia |
| TB.8 | **SDD bump PR B** — `feature.yaml` artifacts: plan `0.1.4-rc1 → 0.1.4`, tasks `0.1.1 → 0.1.2`. `plan.md` 0.1.4-rc1 (draft) → 0.1.4 (approved) con §7.10 H4.3/H4.4 + H4.5 (hallazgo casing). `tasks.md` 0.1.1 → 0.1.2 con esta sección Capa PR-B. CHANGELOG `[0.1.4]` actualizado con PR B detallado. | — | done | front-matter |
| TB.9 | **Evidencia + commit + push** — `evidencias/0.1.4/pr_b_v2_activation.txt`. Commit conventional `feat(analisis-pdf-bcp-visa): PR B — categorizer v2 prompt activation + parser backward-compat (H4.3, H4.4)`. Push origin main. | H4.3, H4.4 | done | commit SHA + push log |
| TB.10 | **Revertir runtime a v1 (chore)** — Tras detectar H4.5 (drift `merchant_normalized` no detectado por F1) y aplicar D-hard-3, revertir defaults del módulo `categorizer.py`: `PROMPT_VERSION="v1"`, `PROMPT_PATH=categorizer_v1.md`. Mantener PR B funcional (parser, validator, log buckets, prompt v2 en disco, tests, fixtures, evidencias). Commit `chore(analisis-pdf-bcp-visa): keep categorizer v1 active while v2 hardening runs`. Suite 411 pass. | H4.5, D-hard-3 | done | commit `968c549` |

## Capa PR-B-Hardening — Downstream quality gate (plan@0.1.5 §7.11)

> Sub-fase activa que valida el gate extendido `AC-18` (`spec@0.1.1`)
> antes de re-activar `PROMPT_VERSION="v2"` en runtime. Bloquea SHIP de
> `0.1.4`. NO introduce nuevo runtime: solo evaluación, fixtures,
> evidencia y decisión.

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| TBH.1 | **Revertir runtime a v1 (chore)** — duplicado consciente con TB.10 para trazabilidad de la sub-fase. | H4.5, D-hard-3 | done | commit `968c549` |
| TBH.2 | **Bump `spec.md` 0.1.0 → 0.1.1** — Formalizar `D13` (merchant canonicalization contract) + `AC-18` (gate extendido) + §3.3.1 (downstream impact PFM) + riesgo R-merchant-drift. PATCH aclaratorio: no cambia modelo externo. | D-hard-5, H4.5, H4.6 | done | spec@0.1.1 approved |
| TBH.3 | **Bump `plan.md` 0.1.4 → 0.1.5** — Añadir §7.11 PR-B-hardening con H4.5 (re-clasificado bloqueante), H4.6 (F1 L1 insuficiente), D-hard-1..5, D-inv-6 cerrada, DoD de la sub-fase. | D-hard-1..5 | done | plan@0.1.5 approved |
| TBH.4 | **Bump `tasks.md` 0.1.2 → 0.1.3** — Esta sección Capa PR-B-Hardening con TBH.1..TBH.23. | — | done | tasks@0.1.3 approved |
| TBH.5 | **Update `feature.yaml`** — artifacts {spec: 0.1.1, plan: 0.1.5, tasks: 0.1.3}. status sigue `in_progress`. notes: `blocked_for_ship — PR B hardening/eval pending`. last_updated. | — | todo | feature.yaml diff |
| TBH.6 | **Ajustar `CHANGELOG.md`** — `[0.1.4]` cambia a `[0.1.4] — unreleased`. Añadir sub-sección **PR B candidate** describiendo el estado runtime=v1 + funcionalidad v2 mergeada como candidate + sub-fase hardening bloqueante. Removr fecha falsa. | — | todo | CHANGELOG diff |
| TBH.7 | **Cerrar D-inv-6 en investigation** — `investigations/categorizer_v2_impact.md`: marcar D-inv-6 como cerrada con decisión RIMAC REC VH USD → `Hogar y servicios / Seguro`. Justificación: Rímac es proveedor externo, no cargo propio del banco. Diferir `Seguro vehicular` L2 a v0.2.0. | D-inv-6 | todo | investigation diff |
| TBH.8 | **Generar `extractor_febrero_golden.json`** — Correr `BcpVisaExtractor` sobre `examples/visa/Febrero2026.pdf` vía script ad-hoc. Output: `fixtures/extractor_febrero_golden.json` (raw transactions, determinístico, no LLM). Evidencia: `evidencias/0.1.4/febrero_extractor_fixture_generation.txt`. | D-hard-1, AC-2 | todo | fixture + evidencia |
| TBH.9 | **Crear `categorizer_ground_truth_enero_extended.json`** — 31 tx Enero. Schema híbrido: index, descripcion, expected.{categoria_l1, categoria_l2, merchant_normalized, city, critical_merchant: bool, notes?}, review_status (`approved` \| `needs_human_review`), review_reason. Auto-curar obvios con reglas `merchant_canonicalization_rules.md`. Marcar ambiguos `needs_human_review`. | AC-18, D-hard-4 | todo | fixture |
| TBH.10 | **Crear `categorizer_benchmark_febrero.json`** — Sobre `extractor_febrero_golden.json`. Mismo schema híbrido. RIMAC → `Hogar y servicios / Seguro` (D-inv-6). VIA MIX → `needs_human_review`. Casos mínimos: RIMAC, VIA MIX, PROMART, FERREINKA, Apple, Netflix, supermercados recurrentes, Smart Fit, pagos BCP. | AC-18, D-hard-1, D-hard-4, D-inv-6 | todo | fixture |
| TBH.11 | **Crear `merchant_canonicalization_rules.md`** — Evidencia auditable de reglas: Title Case, expansión abreviaturas (HOSP→Hospital, LAB→Laboratorio), marcas comerciales preservadas, anti-fragmentación, ejemplos canónicos enumerados. Trazabilidad para review humano. | D13, D-hard-4 | todo | `evidencias/0.1.4/merchant_canonicalization_rules.md` |
| TBH.12 | **Batch `ask_user` único needs_human_review** — Consolidar Enero + Febrero needs_human_review en una sola interacción. Por cada caso: proposed, alternativa, razón, impacto downstream. Resolver todos los critical merchants antes de evaluar. | D-hard-4 | todo | resolución documentada en review_reason de ambos fixtures |
| TBH.13 | **Editar `categorizer_v2.md`** — Línea 6 (o donde aparezca): remover mención `GPT-5.5-mini`. Hacer model-agnostic o alinear a `gpt-5.4-mini`. Confirmar §Entrada coincide con `_build_user_payload v2` (`{index, descripcion, monto: number, fecha: YYYY-MM-DD, tipo_operacion}`, sin currency). | D-hard-2, AC-18 §8 | todo | prompt diff |
| TBH.14 | **Crear evaluador extendido** — `backend/tests/tools/evaluate_categorizer_prompt_quality.py` o extender `scripts/measure_categorizer_f1.py`. Métricas: L1 accuracy, F1 macro L1, L2 exact, merchant_normalized exact, city exact, critical regressions count, drift count por tipo (merchant_normalization, category_regression, l2_regression, location_regression, output_shape_regression), stability diff entre runs. Comparaciones: expected vs v1, expected vs v2, v1 vs v2. | AC-18 | todo | herramienta + uso documentado |
| TBH.15 | **Enero v1 baseline con métricas extendidas** — Reusar `evidencias/0.1.4/f1_v1_baseline.txt` si las métricas básicas alcanzan, o re-correr evaluador extendido para `evidencias/0.1.4/merchant_normalization_enero_v1.txt` completo. | AC-18, D-hard-2 | todo | evidencia |
| TBH.16 | **Enero v2 evaluación extendida** — Correr evaluador con `PROMPT_VERSION=v2`. Outputs: `evidencias/0.1.4/f1_v2_run.txt` + `evidencias/0.1.4/merchant_normalization_enero_v2.txt`. Gates AC-18: L1=1.0, F1≥0.99, L2≥0.98, merchants≥0.95, 0 critical regressions. | AC-18, D-hard-2 | todo | evidencia |
| TBH.17 | **Stability Enero v2 3-run** — Correr Categorizer v2 sobre Enero 3 veces. Outputs: `evidencias/0.1.4/v2_stability_3_runs_enero.{txt,json}`. Verificar L1/L2/merchant/city idénticos. confidence puede variar pero bucket high/medium/low coincide. | AC-18 §3, D-hard-2 | todo | evidencia |
| TBH.18 | **Febrero v2 1-run (escalar a 3 si sospechoso)** — Correr Categorizer v2 sobre `extractor_febrero_golden.json`. Output: `evidencias/0.1.4/categorizer_benchmark_febrero_results.txt`. Escalation triggers (D-hard-2): drift critical merchants, recurring inconsistente, low confidence general, sospechoso RIMAC/VIA MIX, diff relevante contra expected. | AC-18, D-hard-1, D-hard-2, D-inv-6 | todo | evidencia |
| TBH.19 | **Diff v1 vs v2 Enero** — `evidencias/0.1.4/diff_per_tx_v1_vs_v2.json`. Por tx: index, descripcion, expected, v1, v2, merchant_changed, categoria_l1_changed, categoria_l2_changed, city_changed, confidence_changed, drift_type, decision (`accepted` \| `rejected` \| `needs_human_review`), decision_reason. Drift en critical merchants bloquea SHIP. | AC-18 §5 | todo | evidencia |
| TBH.20 | **Recurring merchants Enero vs Febrero v2** — `evidencias/0.1.4/recurrent_merchants_enero_febrero_v2.json`. Verificar Apple, Netflix, Smart Fit, Metro, Plaza Vea, BCP Banca Móvil canonicalizan idénticos entre meses. | AC-18 §6 | todo | evidencia |
| TBH.21 | **Tests anti-silent-degradation** — Añadir a `tests/unit/workflows/test_categorizer.py`: (a) v2 response con `location.city="Lima"` → `Transaction.city == "Lima"`, (b) v2 response con `location.district="Chorrillos"` no rompe (district descartado), (c) v2 response sin city → `Transaction.city is None`, (d) campos extra no aprobados se descartan silenciosamente solo si están explícitamente aprobados (auditable), (e) caso `HOSP LA SOLIDARIDAD` → canonicaliza a `Hospital La Solidaridad` o queda `needs_human_review` (no degradación silenciosa). | AC-18 §7, H4.5 | todo | tests verdes + cov 100% |
| TBH.22 | **Crear `prompt_v2_gate_summary.md` consolidado** — `evidencias/0.1.4/prompt_v2_gate_summary.md`. Consolida todas las evidencias TBH.15..TBH.20, métricas, decisiones humanas del TBH.12, waivers si aplica. Base auditable para decisión final SHIP. | AC-18 §10 | todo | evidencia |
| TBH.23 | **Decisión final SHIP/defer/revert** — Si todos los gates pasan: commit `feat(analisis-pdf-bcp-visa): activate categorizer v2 after extended quality gates` reactivando `PROMPT_VERSION="v2"` + `PROMPT_PATH=categorizer_v2.md` + autorizar SHIP. Si falla algún gate: opción (a) revertir PR B, (b) cerrar 0.1.4 solo con PR A y mover PR B a 0.1.5+, (c) mantener v2 experimental. Documentar decisión en `evidencias/0.1.4/prompt_v2_gate_summary.md` con `decision_outcome`. | AC-18 §12 | todo | commit + decisión documentada |

## Capa 1 — Extractor TDD-first

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T1.1 | **pdfplumber install** — Agregar `pdfplumber>=0.11` a `backend/pyproject.toml` deps + `uv sync`. Verificar import OK. | D9 | todo | `uv run python -c "import pdfplumber; print(pdfplumber.__version__)"` |
| T1.2 | **Pydantic models** — Crear `backend/src/workflows/monthly_analysis/models.py` con `StatementHeader`, `RawTransaction`, `ExtractedStatement`, `CategoriaL1` enum, `Transaction`, `CategorizedTransactions`, `MonthlyAnalysis`, `AnalysisSummary`, `CategorySpend`. | spec §3.2, §3.3, D6 | todo | archivo creado + lint OK |
| T1.3 | **Generar golden file** — Abrir `examples/visa/Enero2026.PDF.pdf` con pdfplumber en REPL, extraer header + 31 transacciones manualmente, persistir como `FEATURES/analisis-pdf-bcp-visa/fixtures/extractor_golden.json`. Revisión humana obligatoria. | spec §6.1, D11 | todo | `fixtures/extractor_golden.json` creado |
| T1.4 | **Test golden Extractor** — Crear `backend/tests/unit/workflows/test_extractor.py` que lee golden file y asierta cada campo con valores exactos. Test corre ANTES del código de implementación. | AC-2, D11, ADR-002 | todo | `pytest tests/unit/workflows/test_extractor.py` → ROJO inicialmente |
| T1.5 | **Implementar `extractor.py`** — `backend/src/workflows/monthly_analysis/extractor.py` con `extract(pdf_bytes: bytes) -> ExtractedStatement`. Parser determinístico del header + tabla transacciones con pdfplumber. | D9, D11 | todo | T1.4 → VERDE |
| T1.6 | **Edge cases Extractor** — Tests: bytes vacíos → raise; PDF sin tabla → raise; header truncado → raise específico con mensaje accionable. | D11 | todo | tests pasan |
| T1.7 | **Verificar suite completa** — `pytest tests/` → todos pass. | — | todo | Output 92+N tests pass |

## Capa 2 — Categorizer LLM

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T2.1 | **Prompt v1** — Crear `backend/src/workflows/monthly_analysis/prompts/categorizer.md` con instrucciones + enum L1 + ejemplos peruanos (Galax Market → Alimentación, Netflix → Suscripciones, Guardia Peruana → Restaurantes, etc.). | spec §3.3, D5, D6 | todo | archivo creado |
| T2.2 | **Implementar Categorizer** — `backend/src/workflows/monthly_analysis/categorizer.py` con `async categorize(extracted, foundry_client, prompt_version, model_version) -> CategorizedTransactions`. Build prompt + call FoundryChatClient con structured output + `temperature=0` + parse defensivo. | spec §3.3, D5 | todo | archivo creado |
| T2.3 | **Tests unit Categorizer (Capa 1 mock)** — `backend/tests/unit/workflows/test_categorizer.py` con FoundryChatClient mockeado: prompt building, parse OK, fallback JSON inválido, normalización al enum L1, Foundry 429 → raise. | AC-3, D4 capa 1 | todo | 6+ tests pass |
| T2.4 | **Generar ground truth manual** — Asignar L1 esperada a las 31 transacciones de `Enero2026.PDF.pdf`. Persistir como `FEATURES/analisis-pdf-bcp-visa/fixtures/categorizer_ground_truth.json`. Revisión humana. | D4 capa 3 | todo | archivo creado |
| T2.5 | **Test eval LLM** — `backend/tests/eval/test_categorizer_eval.py` con `@pytest.mark.eval_llm`: corre Categorizer real sobre 31 transacciones, mide F1 ponderado contra ground truth, asserta ≥0.95. | D4 capa 3 | todo | `pytest -m eval_llm` pass |
| T2.6 | **Test smoke real** — `backend/tests/smoke/test_foundry_real.py` con `@pytest.mark.foundry_real`: 1 transacción → categoría válida. Skip si no hay az login. | D4 capa 2 | todo | `pytest -m foundry_real` pass (manual) |
| T2.7 | **Registrar markers** — `pyproject.toml`: agregar `foundry_real` y `eval_llm` a `[tool.pytest.ini_options].markers`. | — | todo | warnings desaparecen |

## Capa 3 — Workflow + DB + Endpoints

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T3.1 | **Migration 009** — `backend/alembic/versions/009_monthly_analyses.py` con tabla `monthly_analyses` (id, pdf_id UNIQUE, user_id, workflow_run_id, status CHECK, payload, steps JSONB DEFAULT '{}', model_versions, prompt_versions, error_message, error_at, started_at, completed_at) + RLS policy `monthly_analyses_owner` usando `app.current_user_id`. | AC-1, D7, ADR-001 | todo | `alembic upgrade head` → 009 |
| T3.2 | **Verificar migration en local** — Aplicar migration y validar schema con `\d monthly_analyses` + `pg_policies`. | AC-1 | todo | Output schema correcto |
| T3.3 | **Repository** — `backend/src/app/analysis/repository.py` con `AnalysisRow` dataclass + `AnalysisRepo` (find_by_pdf_id, insert con ON CONFLICT, update_status, update_step jsonb_set, update_payload). GUC `app.current_user_id` antes de cada query. Patrón `users_repo.py`. | spec §3.4, ADR-001 | todo | archivo creado |
| T3.4 | **Schemas API** — `backend/src/app/analysis/schemas.py` Pydantic: `AnalysisStatusResponse`, `MonthlyAnalysis`, `AnalysisSummary`, `CategorySpend`. | spec §3.5 | todo | archivo creado |
| T3.5 | **Orquestador `workflow.py`** — `backend/src/workflows/monthly_analysis/workflow.py` con `async run_monthly_analysis(analysis_id, repo, blob_client, foundry_client)`. Calcular `input_hash` por nodo. Lógica retry condicional. Persistir `steps.<nodo>` tras cada nodo. Calcular `AnalysisSummary` + persistir `payload`. | spec §3.1, D2, D10 | todo | archivo creado |
| T3.6 | **Routes** — `backend/src/app/analysis/routes.py` con `POST /analysis/{pdf_id}/run` (idempotente D2) + `GET /analysis/{pdf_id}`. Validar pdf_id pertenece al user. Lanzar workflow con `BackgroundTasks`. | spec §3.5, D2, D8 | todo | endpoints visibles en `/openapi.json` |
| T3.7 | **Wire** en `framework/api/server.py`: `app.include_router(analysis_router)`. | — | todo | endpoint accesible vía curl |
| T3.8 | **Tests integration POST** — `backend/tests/integration/test_analysis_routes.py`: POST sin row → 202 + crea + BackgroundTask llamado; POST running → 202 sin duplicar; POST completed → 200 cacheado; POST failed → retry; POST pdf_id otro user → 404. | AC-6 a AC-10 | todo | 5+ tests pass |
| T3.9 | **Tests integration GET** — GET running → 200 con steps_summary sin payload; GET completed → 200 con payload completo; GET inexistente → 404. | AC-11, AC-12 | todo | 3 tests pass |
| T3.10 | **Test integration retry compatibility** — Simula `steps.extractor.completed` con `input_hash` distinto → re-ejecuta Extractor; mismo `input_hash` + mismo `model/prompt_version` → reusa. | AC-5, D2 | todo | 2 tests pass |
| T3.11 | **Test integration workflow E2E (Foundry mockeado)** — Crear PDF + análisis status=pending → orquestador → status=completed con payload poblado correctamente (header + transactions + summary). | AC-4 | todo | 1 test pass |
| T3.12 | **Coverage check** — `pytest --cov=app.analysis --cov=workflows.monthly_analysis --cov-fail-under=80` pass. | AC-17 | todo | Output coverage ≥80% |

## Capa 4 — Frontend

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T4.1 | **Install NGX Charts** — `npm install --save @swimlane/ngx-charts d3` en `frontend/`. | D3 | todo | `package.json` actualizado |
| T4.2 | **Model `analysis.model.ts`** — `frontend/src/app/services/model/analysis.model.ts` con `AnalysisStatus`, `MonthlyAnalysis`, `CategorySpend`, `Transaction`, `CategoriaL1` (mirror del backend). | spec §3.5 | todo | archivo creado |
| T4.3 | **Service `analysis.service.ts`** — Métodos `run(pdfId)`, `get(pdfId)`, `pollUntilTerminal(pdfId, intervalMs=2000)` con `interval + switchMap + takeUntilDestroyed + takeWhile`. | spec §3.6 | todo | archivo creado |
| T4.4 | **`AnalysisPageComponent`** — `frontend/src/app/components/analysis-page/analysis-page.ts` con signal `state` union + OnInit dispara POST. Si 200 (completed) → render directo. Si 202 → polling. Botón "Reintentar" en `failed`. | AC-13, GWT AC-UI-01 | todo | componente creado |
| T4.5 | **`CategorySpendChartComponent`** — `frontend/src/app/widgets/analysis/category-spend-widget/category-spend-chart.component.ts` con `NgxChartsModule` + pie/doughnut con 13 colores por L1. | D3, AC-14 | todo | componente creado |
| T4.6 | **`CategorySpendListComponent`** — Tailwind list con monto, % y n_transactions por categoría. Sin NGX. Tabular numbers para a11y. | D3, D10, AC-14 | todo | componente creado |
| T4.7 | **`CategorySpendWidget` container** — Importa Chart + List, renderea ambos (visibility según breakpoint Tailwind o ambos siempre). | D3, AC-14 | todo | componente creado |
| T4.8 | **`TransactionsListWidget`** — Tabla mobile-first con filtro signal por L1, formato es-PE para fechas (helper `formatPeriodEs` ya existente). | AC-14 | todo | componente creado |
| T4.9 | **Ruta `/app/analysis/:pdfId`** — Agregar a `app.routes.ts` como children de `app` con `authGuard`. | spec §3.6 | todo | navegación funciona |
| T4.10 | **Botón "Analizar"** en `<pdfs-list>` — Edit `frontend/src/app/components/pdfs-list/pdfs-list.ts` con `routerLink="/app/analysis/{{ pdf.id }}"`. | AC-15 | todo | botón visible en cada card |
| T4.11 | **Karma tests** — Tests Karma para utility de cálculo de % por categoría (si hay lógica determinística). | ADR-002 capa 1 | todo | tests pass |
| T4.12 | **Build production** — `npx ng build --configuration production` clean. | — | todo | build OK |

## Capa 5 — Cierre

| ID | Task | Refs | Estado | Evidencia |
|---|---|---|---|---|
| T5.1 | **Run full backend suite** — `pytest tests/` → todos pass (92 existing + nuevos). | AC-16 | todo | Output `N passed` |
| T5.2 | **Run Karma** — `npx ng test --watch=false --browsers=ChromeHeadless` → pass. | AC-17 | todo | Output `N SUCCESS` |
| T5.3 | **Smoke manual E2E** — Subir `Enero2026.PDF.pdf` con cuenta Google → click "Analizar" → ver banner running → ver análisis completo con widgets. Documentar tiempos. | AC-13, GWT AC-UI-01 | todo | screenshots en `evidencias/` |
| T5.4 | **Smoke caché** — Hard refresh la página → debe renderear directo sin polling. | GWT AC-UI-02 | todo | screenshot timing en `evidencias/` |
| T5.5 | **Smoke retry** — Forzar `status=failed` en DB → click "Reintentar" → ver que el orquestador retoma de `steps.extractor.completed` (no re-parsea PDF). | GWT AC-UI-03 | todo | log de retry |
| T5.6 | **Capturar evidencias** — Screenshots de los 4 estados UI + log de retry + output `pytest` final + output Karma + output `ng build`. Guardar en `FEATURES/analisis-pdf-bcp-visa/evidencias/`. | DoD | todo | dir con archivos |
| T5.7 | **Actualizar `feature.yaml`** — `status: released`, `last_updated`. | DoD | todo | feature.yaml actualizado |
| T5.8 | **CHANGELOG `[0.1.0]`** — Entry con fecha, Added (resolver + workflow + endpoints + widgets), Security, Decisions D1-D12, Evidence, Pre-requisitos. | DoD | todo | CHANGELOG.md actualizado |
| T5.9 | **Snapshot inmutable** — Crear `versions/v0.1.0/` con `feature.yaml`, `spec.md`, `plan.md`, `tasks.md`, `CHANGELOG.md`, `manifest.yaml`, `evidencias/`. | DoD | todo | dir snapshot inmutable |
| T5.10 | **Actualizar CONTEXT.md** — Mapa de features → marcar `analisis-pdf-bcp-visa@0.1.0` como `released`; agregar términos nuevos del dominio al glosario si aplica (e.g. `input_hash`, `steps JSONB`). | — | todo | CONTEXT.md actualizado |
| T5.11 | **Mark SQL todos done** — `UPDATE todos SET status='done' WHERE id='analisis-pdf-bcp-visa-impl'`. | — | todo | SQL exec OK |

## Resumen

- **Total tasks**: 42 (7 Capa 1 · 7 Capa 2 · 12 Capa 3 · 12 Capa 4 · 11 Capa 5).
- **Criterios de aceptación cubiertos**: 17/17 (AC-1 a AC-17 spec §6.3).
- **Tests TDD requeridos**: golden Extractor + ~10 unit Categorizer + ~12 integration + opcional 1 eval + opcional 1 smoke real + ~3 Karma.
- **Coverage target**: ≥80% en `app.analysis` y `workflows.monthly_analysis`.

## Definition of Done

Per metodología §14.1 + spec §6 + plan §4 Capa 5:

- [ ] Todos los tasks T1-T5 en estado `done` o `skipped` justificados.
- [ ] AC-1 a AC-17 verificados.
- [ ] `pytest tests/` verde con coverage ≥80% en código nuevo.
- [ ] Karma frontend verde.
- [ ] `ng build --configuration production` clean.
- [ ] Smoke manual E2E completado con Foundry real + Google login + `Enero2026.PDF.pdf`.
- [ ] Eval LLM `pytest -m eval_llm` con F1 ≥0.95.
- [ ] Evidencias en `evidencias/`.
- [ ] `CHANGELOG.md [0.1.0]` con fecha.
- [ ] Snapshot `versions/v0.1.0/` inmutable.
- [ ] `feature.yaml` → `status: released`.
- [ ] `CONTEXT.md` mapa de features actualizado.

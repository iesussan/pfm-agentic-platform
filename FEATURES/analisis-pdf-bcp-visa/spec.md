---
feature: analisis-pdf-bcp-visa
artifact: spec
version: 0.1.1
status: approved
depends_on:
  - framework-base@>=0.1.0
  - auth-oauth@>=0.1.2
  - gestion-pdfs@>=0.1.0
  - observability-and-error-handling@>=0.1.0
  - adr-001       # GUC RLS namespace
  - adr-002       # Testing pyramid (TDD + BDD)
  - adr-004       # Observability & error taxonomy
supersedes: spec@0.1.0
---

# Spec — `analisis-pdf-bcp-visa@0.1.1` (vertical slim)

> **Bump PATCH** desde `0.1.0`. **Contract sharpening**: formaliza
> `merchant_normalized` como contrato funcional auditable con reglas
> explícitas, ejemplos normativos y gate de quality.
>
> El comportamiento externo no cambia. La estructura de `Transaction` no
> cambia. La spec preexistente ya mostraba ejemplo `"Galax Market" desde
> "GALAX MARKET Chorrillos PE"` (§3.3), pero sin AC verificable. Esta
> versión añade `AC-18` para que la canonicalización deje de ser implícita
> y `F1 macro L1` deje de ser tratado como gate único de calidad LLM
> (mandato §6.3, D13).

## 1. Objetivo

Entregar el **primer flujo end-to-end de análisis de estado de cuenta BCP Visa** en miluca. Vertical slim: extracción determinística + categorización LLM + persistencia + UI con visualizaciones.

NO incluye PatternDetector (hormigas, anomalías), Advisor (recomendaciones Markdown), Normalizer separado, SSE streaming ni 8 widgets. Esos pasan a v0.2.0+.

## 2. Capability del negocio

> *"El usuario, tras subir un PDF de tarjeta BCP Visa, navega a `/app/analysis/:pdfId` (o hace click en 'Analizar' desde la lista de PDFs). El frontend dispara `POST /analysis/{pdf_id}/run` (idempotente). Si el análisis no existe, el backend crea una fila en `monthly_analyses` con `status=pending` y ejecuta el workflow async en `BackgroundTasks`. El frontend hace polling de `GET /analysis/{pdf_id}` cada 2s. El backend ejecuta dos nodos en secuencia: (1) Extractor determinístico con `pdfplumber` parsea header + 31 transacciones; (2) Categorizer LLM (`gpt-5.4-mini`) asigna a cada transacción una categoría L1 (enum cerrado de 13) + L2 libre. Cuando `status=completed`, el frontend deja de pollear y renderea: un `CategorySpendWidget` con gráfico de gasto por categoría (NGX Charts) + lista textual accesible, más un `TransactionsListWidget` con la tabla categorizada filtrable por L1. Si el workflow falla, el usuario ve `failed` con CTA 'Reintentar'. El retry conserva nodos ya completados si el `model_version` / `prompt_version` / `input_hash` siguen siendo compatibles, ahorrando re-parseo de PDF y calls de Foundry."*

## 3. Alcance

### 3.1 Workflow MAF — 2 nodos

```
PDF (Blob)
   │
   ▼
[1] Extractor      (pdfplumber, sin LLM, determinístico)
   │
   ▼
[2] Categorizer    (FoundryChatClient deployment_mini, structured output, temperature=0)
   │
   ▼
monthly_analyses.payload (MonthlyAnalysis Pydantic JSONB)
```

Orquestador propio (NO `WorkflowBuilder` de MAF v0.1.0 — la spec lo evalúa como deuda v0.2.0 si la complejidad crece). v0.1.0 usa una función async `run_monthly_analysis(analysis_id)` que:

1. Lee `monthly_analyses` row + `pdfs.blob_path`.
2. Verifica `steps.extractor`: si compatible y `completed`, reusa output. Si no, ejecuta Extractor y persiste `steps.extractor`.
3. Verifica `steps.categorizer`: si compatible y `completed`, reusa output. Si no, ejecuta Categorizer y persiste `steps.categorizer`.
4. Si ambos completados, calcula `summary` (totales por categoría) y persiste `payload` + `status=completed`.
5. Si cualquier paso falla, persiste `status=failed` + `error_message` + `error_at`. Preserva `steps.<otro_nodo>.completed` para retry.

### 3.2 Nodo Extractor (determinístico)

**Input**: `pdf_id` (UUID), `blob_path` (string).

**Procesamiento**:

- Descarga blob via Managed Identity (`framework.core.bootstrap.providers.blob_provider`).
- Usa `pdfplumber.open(stream)` para extraer texto + tablas.
- Parser determinístico de la cabecera (header) — 13 campos.
- Parser determinístico de la tabla de transacciones — 31 filas esperadas en `Enero2026.PDF.pdf`.

**Output**: `ExtractedStatement` Pydantic:

```python
class ExtractedStatement(BaseModel):
    header: StatementHeader
    transactions: list[RawTransaction]

class StatementHeader(BaseModel):
    card_last4: str
    period_start: date
    period_end: date
    payment_due_date: date
    linea_credito_soles: Decimal
    linea_utilizada_soles: Decimal
    credito_disponible_soles: Decimal
    pago_minimo_soles: Decimal
    pago_minimo_usd: Decimal
    pago_total_soles: Decimal
    pago_total_usd: Decimal
    tea_compras_soles: Decimal
    tea_compras_usd: Decimal

class RawTransaction(BaseModel):
    fecha_proceso: date
    fecha_consumo: date
    descripcion: str          # raw del PDF
    tipo_operacion: Literal["CONSUMO", "PAGO"]
    monto: Decimal            # positivo CONSUMO, negativo PAGO
    currency: Literal["PEN", "USD"]
```

**Reglas de parseo**:

- Mes abreviado castellano (Dic, Ene, Feb, ...) → mes numérico.
- Fecha año implícito: si `fecha_consumo` mes ≥ `period_start.month` → mismo año que `period_start`; si menor → año siguiente.
- Monto positivo en columna "Soles" → currency `PEN`. Positivo en columna "Dolares" → `USD`. Negativo → PAGO.

**TDD-first** (ADR-002): el test golden se escribe ANTES del código. Valores exactos sobre `examples/visa/Enero2026.PDF.pdf` — ver §6 golden data.

### 3.3 Nodo Categorizer (LLM)

**Input**: `ExtractedStatement` (header + 31 raw transactions).

**Procesamiento**:

- Construye prompt con instrucciones (incluyendo enum L1 + ejemplos peruanos) + lista de transacciones (descripción + monto + tipo).
- Llama `FoundryChatClient` (`deployment_mini`) con `temperature=0` y `response_format={"type": "json_schema", "json_schema": <CategorizedTransactionsSchema>}`.
- Parsea response Pydantic. Si falla parsing → log + raise (fallback `categoria_l1="Otros"` solo si la respuesta es completamente vacía).
- Normaliza `categoria_l1` al enum estricto. Si LLM devuelve un valor fuera del enum → fallback `"Otros"` + log warning.

**Output**: `CategorizedTransactions`:

```python
class CategoriaL1(str, Enum):
    ALIMENTACION    = "Alimentación"
    RESTAURANTES    = "Restaurantes"
    SALUD           = "Salud"
    BIENESTAR       = "Bienestar"
    TRANSPORTE      = "Transporte"
    SUSCRIPCIONES   = "Suscripciones"
    VIAJES          = "Viajes"
    HOGAR_SERVICIOS = "Hogar y servicios"
    COMPRAS         = "Compras"
    ENTRETENIMIENTO = "Entretenimiento"
    EDUCACION       = "Educación"
    CARGOS_BANCARIOS = "Cargos bancarios"
    OTROS           = "Otros"

class Transaction(RawTransaction):
    merchant_normalized: str           # "Galax Market" desde "GALAX MARKET Chorrillos PE"
    city: str | None
    categoria_l1: CategoriaL1
    categoria_l2: str                  # libre, string corto
```

#### 3.3.1 Merchant normalization — contrato funcional (0.1.1)

`merchant_normalized` no es un detalle estético. Es un campo de
**contrato funcional PFM downstream**. Drift no detectado en este campo
degrada todo el ecosistema de funcionalidades aguas abajo (presentes y
planeadas):

- **Aggregations por merchant** (`/app/analysis` resumen) — un merchant
  fragmentado en `"HOSP LA SOLIDARIDAD"` + `"Hospital La Solidaridad"`
  produce dos rows distintos en la lista y dos buckets distintos en
  cualquier `group by merchant`.
- **Recurring expense detection** (`pattern-detector` v0.2.0+) — la
  detección de gastos recurrentes (Netflix, Apple, Smart Fit, seguros)
  se basa en igualdad de `merchant_normalized` entre meses. Drift entre
  meses **rompe la detección de suscripciones**.
- **Anomaly detection** (`pattern-detector` v0.2.0+) — la baseline de
  un merchant requiere historia multi-mes consistente. Si en Enero el
  merchant es `"Smart Fit"` y en Febrero `"SMART FIT GYM"`, la anomalía
  de monto se calcula sobre dos historias distintas.
- **Cross-month analytics** (`analisis-multimes` Fase 2) — comparar
  gasto en `"Apple"` entre meses requiere que el string sea idéntico.
- **UX consistency** — el usuario debe ver el mismo nombre comercial
  todos los meses para confiar en sus reportes.

Reglas de canonicalización (normativas):

1. **Title Case** por defecto (`"Galax Market"`, no `"galax market"`
   ni `"GALAX MARKET"`).
2. **Expandir abreviaturas obvias**: `HOSP → Hospital`,
   `LAB → Laboratorio(s)`, `INKA → Inka` (si forma parte del nombre).
3. **Preservar marcas comerciales oficiales** tal como las usa la
   marca (`"KFC"`, `"BCP"`, `"PROMART"` si la marca lo escribe así).
   Cuando una marca usa ALL CAPS, ese es su canon.
4. **No fragmentar merchants equivalentes**. `"Smart Fit"` y
   `"SmartFit"` no coexisten: se elige uno como canónico y se aplica
   en todas las apariciones (Enero, Febrero, ...).
5. **No inferir merchants no presentes en la descripción**. Si la
   descripción es `"VIA MIX"` y no hay evidencia clara de qué merchant
   real es, no inventar: marcar como `needs_human_review` en evaluación
   o devolver la descripción tal cual.
6. **City stripping**: separar ciudad del nombre del merchant cuando
   la descripción la incluya (`"GALAX MARKET Chorrillos PE"` →
   `merchant_normalized="Galax Market"`, `city="Chorrillos"`).

Ejemplos normativos:

| Descripción raw                  | `merchant_normalized` esperado |
|----------------------------------|--------------------------------|
| `GALAX MARKET Chorrillos PE`     | `Galax Market`                 |
| `HOSP LA SOLIDARIDAD`            | `Hospital La Solidaridad`      |
| `LAB ROE LIMA`                   | `Laboratorio Roe`              |
| `INKAFARMA SJL`                  | `Inkafarma`                    |
| `METRO MFAE LIMA`                | `Metro`                        |
| `PLAZA VEA PVEA SAN BORJA`       | `Plaza Vea`                    |
| `APPLE.COM/BILL CUPERTINO US`    | `Apple`                        |
| `NETFLIX.COM`                    | `Netflix`                      |
| `BCP BANCA MOVIL`                | `BCP Banca Móvil`              |
| `KFC IKF MIRAFLORES`             | `KFC`                          |

Contrato de evaluación:

- **F1 macro L1 no es gate suficiente** para validar cambios de prompt
  LLM. La spec exige también métricas de canonicalización (ver AC-18 y
  D13). Esto cierra la sub-fase `PR B hardening/eval` documentada en
  `plan@0.1.5`.

**Configuración**:

- Deployment: `settings.foundry.deployment_mini` (default `gpt-5.4-mini`, configurable).
- Modelo y prompt versionados (ver D2 §4 y `steps.categorizer.model_version` / `prompt_version`).

**Tests** — triple capa (D4):

1. **Unit con FoundryChatClient mockeado** (CI obligatorio): contrato in/out, prompt building, parseo de structured output, fallback JSON inválido, normalización al enum L1, manejo de errores Foundry (429, timeout, auth).
2. **Smoke real** opcional `pytest -m foundry_real`: skip si no hay `az login` válido o `[foundry].project_endpoint` configurado. 1 transacción de muestra → categoría válida del enum.
3. **Eval golden** opcional `pytest -m eval_llm`: corre Categorizer sobre las 31 transacciones de `Enero2026.PDF.pdf` contra ground truth. Criterio: **F1 ponderado ≥ 0.95**.

### 3.4 Tabla `monthly_analyses`

```sql
CREATE TABLE monthly_analyses (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pdf_id          UUID NOT NULL REFERENCES pdfs(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    workflow_run_id TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'running', 'completed', 'failed')),
    payload         JSONB,
    steps           JSONB NOT NULL DEFAULT '{}'::jsonb,
    model_versions  JSONB NOT NULL DEFAULT '{}'::jsonb,
    prompt_versions JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message   TEXT,
    error_at        TIMESTAMPTZ,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at    TIMESTAMPTZ,
    UNIQUE (pdf_id)
);

CREATE INDEX monthly_analyses_user_idx ON monthly_analyses (user_id, started_at DESC);

ALTER TABLE monthly_analyses ENABLE ROW LEVEL SECURITY;

CREATE POLICY monthly_analyses_owner ON monthly_analyses
  FOR ALL
  USING (user_id = current_setting('app.current_user_id', true)::uuid)
  WITH CHECK (user_id = current_setting('app.current_user_id', true)::uuid);
```

Migration: `009_monthly_analyses.py` (head actual: 008).

**Forma de `steps` por nodo**:

```json
{
  "extractor": {
    "status": "completed",
    "started_at": "2026-05-10T20:30:00Z",
    "completed_at": "2026-05-10T20:30:02Z",
    "model_version": null,
    "prompt_version": null,
    "input_hash": "sha256:abc...",
    "attempt": 1,
    "output": { "header": {...}, "transactions": [...] }
  },
  "categorizer": {
    "status": "failed",
    "started_at": "2026-05-10T20:30:02Z",
    "completed_at": null,
    "model_version": "gpt-5.4-mini@2026-03-05",
    "prompt_version": "v1",
    "input_hash": "sha256:def...",
    "attempt": 1,
    "error": "Foundry 429 quota"
  }
}
```

`input_hash` = SHA-256 determinístico del input del nodo. Para Extractor: hash de `blob_path` + `pdf.sha256` (fingerprint del archivo). Para Categorizer: hash de `extractor.output` (transacciones raw).

### 3.5 Endpoints HTTP

| Método | Path | Auth | Códigos | Propósito |
|---|---|---|---|---|
| `POST` | `/analysis/{pdf_id}/run` | bearer | **202** (nuevo / running / retry) · **200** (completed cacheado) · **404** (pdf no del user) | Crea o reusa análisis. Idempotente por `(user_id, pdf_id)`. Lanza workflow async si aplica. |
| `GET` | `/analysis/{pdf_id}` | bearer | **200** (status + payload si completed) · **404** (no existe) | Fuente de verdad para polling frontend. |

**Schemas**:

```python
class AnalysisStatusResponse(BaseModel):
    analysis_id: str
    pdf_id: str
    workflow_run_id: str
    status: Literal["pending", "running", "completed", "failed"]
    started_at: datetime
    completed_at: datetime | None
    error_message: str | None
    error_at: datetime | None
    payload: MonthlyAnalysis | None   # solo si completed
    steps_summary: dict[str, str]     # {"extractor": "completed", "categorizer": "running"}

class MonthlyAnalysis(BaseModel):
    header: StatementHeader
    transactions: list[Transaction]
    summary: AnalysisSummary
    generated_at: datetime
    model_versions: dict[str, str]
    prompt_versions: dict[str, str]

class AnalysisSummary(BaseModel):
    total_transactions: int
    total_consumo_soles: Decimal
    total_consumo_usd: Decimal
    by_category_l1: list[CategorySpend]
    period_start: date
    period_end: date

class CategorySpend(BaseModel):
    categoria_l1: CategoriaL1
    total_soles: Decimal
    total_usd: Decimal
    n_transactions: int
    percentage: Decimal               # del total_consumo de la moneda dominante
```

**Comportamiento POST `/analysis/{pdf_id}/run`**:

1. Validar `pdf_id` existe y pertenece a `current_user` (sino 404).
2. Setear GUC `app.current_user_id` (ADR-001) en la transacción.
3. Buscar row en `monthly_analyses` para ese `pdf_id`.
4. Aplicar tabla de §D2 (caché / retry / crear nuevo).

### 3.6 Frontend

Nueva ruta: `/app/analysis/:pdfId` (children del `app-shell`, protegida por `authGuard`).

**Componentes nuevos**:

- `AnalysisPageComponent` (page): orquesta polling + estados UI.
- `CategorySpendWidget`: contiene `CategorySpendChartComponent` (NGX Charts pie/doughnut) + `CategorySpendListComponent` (Tailwind lista).
- `TransactionsListWidget`: tabla mobile-first con filtro por L1.

**Estados UI** (signal-based, OnPush change detection):

| Signal `state` | Render | Polling |
|---|---|---|
| `loading` | Skeleton inicial (GET en vuelo) | — |
| `running` | Banner "Analizando tu estado de cuenta..." + spinner + lista de pasos (`steps_summary` del backend) | Activo cada 2s |
| `completed` | `CategorySpendWidget` + `TransactionsListWidget` | Detenido |
| `failed` | Card de error con `error_message` truncado + botón "Reintentar" que dispara POST `/analysis/{pdf_id}/run` | Detenido |
| `not_found` | Si GET 404 antes del POST inicial: dispara POST automáticamente. | — |

**Polling**: 2s con `interval` + `switchMap` + `takeUntilDestroyed`. Backoff implícito al pasar a `completed/failed` (subscription ends). Cancel automático al navegar fuera.

**Integración con `gestion-pdfs`**:

- Cada card en `<pdfs-list>` agrega un botón "Analizar" que navega a `/app/analysis/:pdfId` (Angular `routerLink`).
- v0.1.0: cero cambios al backend de `gestion-pdfs`. Solo frontend nuevo + dependencia visual del card.

**NGX Charts encapsulado (D3)**:

- Sub-componente `CategorySpendChartComponent` importa `NgxChartsModule` solo en su archivo.
- `CategorySpendListComponent` puramente Tailwind/Angular (sin NGX). Sirve para accesibilidad mobile y screen-readers.
- El widget contenedor decide cuál mostrar (chart por default desktop, lista por default mobile <640px) — pero ambos siempre presentes en DOM para a11y.

### 3.7 Dependencias nuevas

**Backend** (`backend/pyproject.toml`):

```toml
"pdfplumber>=0.11",         # Extracción texto + tablas
```

`pypdf` ya está instalado (`gestion-pdfs`); pdfplumber agrega capacidad de tabla estructurada que pypdf no expone.

**Frontend** (`frontend/package.json`):

```json
"@swimlane/ngx-charts": "^22.0.0",
"d3": "^7.9.0"
```

Encapsulado en `src/app/widgets/analysis/` — NO imports desde `src/app/components/`.

## 4. Decisiones cerradas

| D-id | Decisión | Justificación | Versión |
|---|---|---|---|
| D1 | **Vertical slim**: 2 nodos (Extractor + Categorizer), sin Normalizer/Pattern/Advisor/SSE/8 widgets | Validar primer flujo end-to-end con scope reducido para detectar riesgos de integración temprano. Resto pasa a v0.2.0+. | spec@0.1.0 |
| D2 | **Async + caché + retry condicional con checkpoints livianos por nodo (`steps` JSONB)**. Idempotencia POST por `(user_id, pdf_id)`. Retry reusa nodos `completed` solo si `model_version`/`prompt_version`/`input_hash` coinciden. Durabilidad en Postgres. Redis opcional como cache de lectura si polling DB >50ms (NO v0.1.0) | Workflow puede tardar segundos (Foundry); no bloquear HTTP. Idempotencia evita doble cargo Foundry. Retry inteligente ahorra re-parse PDF y calls LLM. Compatibilidad de versiones evita resultados mezclados. | spec@0.1.0 |
| D3 | **NGX Charts encapsulado** en widgets propios del feature (`CategorySpendChartComponent`). Lista textual obligatoria (`CategorySpendListComponent`) para accesibilidad mobile. No depender solo del color para comunicar info | Valor percibido alto (visualización es central en PFM); evita escribir SVG custom; Tailwind sigue siendo el sistema visual. Lista textual cubre a11y. | spec@0.1.0 |
| D4 | **Test triple capa** para Categorizer LLM: (1) unit con FoundryChatClient mockeado en CI; (2) smoke real opcional `pytest -m foundry_real` (skip si no hay credentials); (3) eval golden `pytest -m eval_llm` con F1≥0.95 contra ground truth | CI siempre verde sin Foundry. Smoke captura quirks reales (DefaultAzureCredential, deployment, parse). Eval detecta degradaciones de prompt/modelo. F1 0.95 = strict pero realista para enum 13 con LLM. | spec@0.1.0 |
| D5 | **`gpt-5.4-mini`** para Categorizer (`settings.foundry.deployment_mini`, configurable via TOML) | Tareas de clasificación con structured output funcionan bien en mini; costo 5-10x menor que gpt-5.4 full | spec@0.1.0 |
| D6 | **13 categorías L1 enum cerrado** + L2 string libre | Permite charts/agregaciones consistentes en L1; L2 da granularidad sin explotar enums | spec@0.1.0 |
| D7 | **Tabla `monthly_analyses` con `status` enum + `steps` JSONB + RLS ADR-001** | Status explícito permite UI states sin ambigüedad; `steps` habilita checkpoints livianos; RLS por GUC consistente con auth-oauth/gestion-pdfs | spec@0.1.0 |
| D8 | **Endpoints custom** `app/analysis/*` (NO endpoint genérico `/workflows/{name}`) | El endpoint genérico es SSE-style con `AsyncIterator`; nuestro modelo es polling. Endpoints custom dan control del shape de respuesta | spec@0.1.0 |
| D9 | **`pdfplumber>=0.11`** para extracción de tabla estructurada (`pypdf` ya está para texto plano de `gestion-pdfs`) | pdfplumber expone `page.extract_tables()` con coords y celdas; pypdf solo texto plano (peor para tablas con celdas vacías) | spec@0.1.0 |
| D10 | **Orquestador async propio** v0.1.0 (función `run_monthly_analysis(analysis_id)` con lectura/escritura DB por step). NO usar `WorkflowBuilder` MAF | Para 2 nodos, MAF agrega complejidad sin ganancia. v0.2.0 evalúa migrar si se agregan PatternDetector + Advisor | spec@0.1.0 |
| D11 | **TDD-first para Extractor** con golden values exactos (31 transacciones + 13 campos header) del fixture `Enero2026.PDF.pdf` | Lógica 100% determinística → cae en §6.1 SDD v2 (golden data obligatoria). ADR-002 capa 1 (TDD unit) | spec@0.1.0 |
| D12 | **Diferido a v0.2.0+**: Normalizer separado · PatternDetector (hormigas/anomalías/suscripciones) · Advisor (recomendaciones Markdown) · SSE streaming · 6 widgets adicionales · Throttle por user · MAF `WorkflowBuilder` formal · Foundry Continuous Evaluation · ADR-004 workflow execution model · Redis cache layer | Mantiene vertical slim factible y reduce riesgo de integración. Cada release subsiguiente agrega 1-2 nodos sin re-arquitectura | spec@0.1.0 |
| D13 | **Merchant canonicalization es contrato funcional**, no estético. `merchant_normalized` debe ser estable multi-run, multi-mes y multi-prompt-version. Reglas explícitas: Title Case, expandir abreviaturas obvias (`HOSP→Hospital`, `LAB→Laboratorio`), preservar marcas comerciales, anti-fragmentación. Cambios de `prompt_version` que degraden `merchant_normalized` en critical merchants requieren waiver humano explícito en evidencia. **`F1 macro L1` NO es gate suficiente** para validar cambios de prompt LLM en este feature. | Drift en `merchant_normalized` invalida silenciosamente downstream PFM: aggregations, recurring detection, anomaly baseline, cross-month analytics, UX consistency (§3.3.1). H4.5 demostró que un prompt v2 puede mantener F1 macro L1 = 1.000 mientras degrada `"Hospital La Solidaridad"` → `"HOSP LA SOLIDARIDAD"` sin ser detectado por el gate F1. Formalizar el contrato es la única forma de hacer auditable el gate de quality LLM. | spec@0.1.1 |

## 5. Out of scope (explícito)

- Multi-mes / análisis agregado (feature `analisis-multimes`, Fase 2).
- ChatAgent conversacional (`chat-financiero`, Fase 2).
- PDFs de otros bancos (Fase 3).
- Re-análisis automático en background (siempre on-demand via POST `/run`).
- Feedback del usuario sobre categorías incorrectas (Fase 2 con embeddings).
- Throttle por user (`max_per_user_per_day`) — v0.2.0.
- MAF `CheckPointProvider` full workflow checkpointing (innecesario para 2 nodos en v0.1.0).
- SSE streaming de progress (en v0.1.0 frontend hace polling de `steps_summary`).
- Frontend Playwright E2E exhaustivo — `qa-e2e` cubre solo `gestion-pdfs` en v0.1.0. Tests Playwright de análisis pasan a `qa-e2e@v0.2.0`.

## 6. Criterios de aceptación

### 6.1 Golden data — Extractor (determinístico)

Fixture canónico: `examples/visa/Enero2026.PDF.pdf`. **Output exacto esperado** tras invocar el Extractor sobre el blob descargado:

**Header** (`StatementHeader`):

```python
StatementHeader(
    card_last4="7703",
    period_start=date(2025, 12, 26),
    period_end=date(2026, 1, 25),
    payment_due_date=date(2026, 2, 23),
    linea_credito_soles=Decimal("20700.00"),
    linea_utilizada_soles=Decimal("2339.35"),
    credito_disponible_soles=Decimal("18360.65"),
    pago_minimo_soles=Decimal("71.76"),
    pago_minimo_usd=Decimal("10.00"),
    pago_total_soles=Decimal("2000.14"),
    pago_total_usd=Decimal("99.10"),
    tea_compras_soles=Decimal("75.00"),
    tea_compras_usd=Decimal("66.00"),
)
```

**Transactions** (`list[RawTransaction]` — 31 elementos). Primeras 3:

```python
RawTransaction(fecha_proceso=date(2025, 12, 29), fecha_consumo=date(2025, 12, 26), descripcion="MFAE01 GUARDIA PERUANA LIMA PE", tipo_operacion="CONSUMO", monto=Decimal("38.60"), currency="PEN"),
RawTransaction(fecha_proceso=date(2025, 12, 29), fecha_consumo=date(2025, 12, 27), descripcion="GALAX MARKET Chorrillos PE", tipo_operacion="CONSUMO", monto=Decimal("18.50"), currency="PEN"),
RawTransaction(fecha_proceso=date(2026, 1, 2), fecha_consumo=date(2025, 12, 31), descripcion="EBN*NETFLIX LIMA PE", tipo_operacion="CONSUMO", monto=Decimal("52.90"), currency="PEN"),
```

Última (la 31):

```python
RawTransaction(fecha_proceso=date(2026, 1, 12), fecha_consumo=date(2026, 1, 10), descripcion="AIRBNB * HMBZAYKDSR 511-708-9777 GB", tipo_operacion="CONSUMO", monto=Decimal("65.48"), currency="USD"),
```

Total esperado: **31 transacciones** · `PAGO` en PEN: 1 (S/2,012.11) · `PAGO` en USD: 1 (US$191.00) · suma `CONSUMO` PEN debe sumar `pago_total_soles - intereses - comisiones`.

El golden file completo se guarda en `fixtures/extractor_golden.json` y los tests del Extractor lo leen y aseveran cada campo.

### 6.2 GWT — UI Analysis page

```
Escenario AC-UI-01 — Primera vez análisis

  Given un usuario autenticado con un PDF `Enero2026.PDF.pdf` ya subido y sin análisis previo,
  When  navega a /app/analysis/<pdf_id>,
  Then  el frontend dispara POST /analysis/<pdf_id>/run y recibe 202,
  And   inicia polling de GET /analysis/<pdf_id> cada 2s,
  And   muestra el banner "Analizando tu estado de cuenta" mientras status=pending o running,
  And   cuando status=completed muestra el CategorySpendWidget y la TransactionsListWidget,
  And   el chart muestra la distribución por las 13 categorías L1 con porcentajes,
  And   la lista textual repite los mismos datos con tabular numbers para a11y.

Escenario AC-UI-02 — Caché HIT

  Given el mismo PDF ya tiene análisis status=completed en DB,
  When  el usuario navega a /app/analysis/<pdf_id>,
  Then  POST /analysis/<pdf_id>/run retorna 200 con payload cacheado directamente,
  And   la UI no hace polling — renderea inmediatamente los widgets.

Escenario AC-UI-03 — Reintento tras fallo

  Given un análisis con status=failed (Foundry 429),
  When  el usuario hace click en "Reintentar",
  Then  POST dispara retry y el frontend reanuda polling,
  And   si los steps.extractor.completed sigue siendo compatible (mismo input_hash y model/prompt_version),
        el orquestador NO re-parsea el PDF; solo re-ejecuta Categorizer.
```

### 6.3 Criterios verificables

1. Migration `009_monthly_analyses.py` aplicada (alembic head → 009). Tabla `monthly_analyses` con `status` CHECK, `steps` JSONB DEFAULT '{}', RLS policy `monthly_analyses_owner` usando `app.current_user_id`.
2. **Golden test del Extractor** (`tests/unit/workflows/test_extractor.py`) pasa: 31 transacciones + 13 campos header con valores exactos de §6.1.
3. **Test unit Categorizer mock** (capa 1 — D4): contrato, prompt building, parseo, fallback JSON inválido, normalización al enum L1, manejo de errores Foundry.
4. **Test integration** workflow completo con Foundry mockeado: orquestador → Extractor real + Categorizer mock → persiste `payload` con summary correcto.
5. **Test integration retry compatibility** (D2): simula `steps.extractor.completed` con `input_hash` distinto → re-ejecuta Extractor; mismo `input_hash` → reusa.
6. `POST /analysis/{pdf_id}/run` con PDF válido sin análisis previo → **202** con `analysis_id` + `workflow_run_id`, crea row `status=pending`, lanza BackgroundTask.
7. `POST /analysis/{pdf_id}/run` con análisis existente `status=running` → **202** sin lanzar segundo workflow.
8. `POST /analysis/{pdf_id}/run` con análisis `status=completed` → **200** con payload cacheado (sin re-ejecutar).
9. `POST /analysis/{pdf_id}/run` con análisis `status=failed` → **202** + retry condicional.
10. `POST /analysis/{pdf_id}/run` con `pdf_id` de otro user → **404** (RLS bloquea).
11. `GET /analysis/{pdf_id}` durante `running` → **200** con `status` + `steps_summary`, sin `payload`.
12. `GET /analysis/{pdf_id}` tras `completed` → **200** con `payload` completo + `MonthlyAnalysis`.
13. Frontend en `/app/analysis/:pdfId`: estados loading/running/completed/failed/not_found renderizados correctamente — verificado manualmente con `Enero2026.PDF.pdf`.
14. `CategorySpendWidget` muestra **gráfico NGX Charts** + **lista textual** simultáneamente; ambos contenido equivalente; mobile-first 375px legible.
15. Botón "Analizar" en `<pdfs-list>` navega correctamente a `/app/analysis/:pdfId`.
16. **Tests backend** `pytest tests/ -q` → todos pass (incluye los nuevos).
17. **`pytest tests/ --cov=app.analysis --cov=workflows.monthly_analysis --cov-fail-under=80`** → coverage ≥80% en código nuevo.
18. **Merchant canonicalization stability gate (D13, 0.1.1)** — antes de aprobar un cambio de `PROMPT_VERSION`, el evaluador extendido (ver `plan@0.1.5 §PR-B-hardening`) debe verificar todas estas métricas contra ground truth curado (`fixtures/categorizer_ground_truth_enero_extended.json` y `fixtures/categorizer_benchmark_febrero.json`):
    - **L1 accuracy = 1.000** sobre ground truth Enero.
    - **F1 macro L1 ≥ 0.99** sobre ground truth Enero.
    - **L2 exact match ≥ 0.98** sobre ground truth Enero.
    - **`merchant_normalized` exact accuracy ≥ 0.95** sobre ground truth Enero curado humano (no v1 output automático).
    - **0 regressions en critical merchants** entre v_prev y v_new salvo waiver humano explícito documentado en `evidencias/<release>/diff_per_tx_v1_vs_v2.json`.
    - **Stability multi-run**: ≥3 runs sobre el mismo input deben producir `categoria_l1`, `categoria_l2`, `merchant_normalized` y `city` idénticos. `confidence` puede variar pero el bucket (low/medium/high) debe coincidir.
    - **Stability multi-mes (recurring merchants)**: Apple, Netflix, Smart Fit, Metro, Plaza Vea, BCP Banca Móvil y demás recurring merchants deben canonicalizar idénticos entre meses del mismo `prompt_version`.
    - **Anti-silent degradation parser**: tests dedicados verifican que ningún campo extra no aprobado (`district`, futuros) se persista en `Transaction` sin decisión explícita, y que merchants con abreviaturas (`HOSP LA SOLIDARIDAD`) canonicalicen al canon esperado o queden `needs_human_review`.
    - **Cualquier gate fallido bloquea la activación del nuevo `PROMPT_VERSION`** en runtime. El nuevo prompt puede vivir en disco como experimental sin ser default.

## 7. Riesgos

| Riesgo | Severidad | Mitigación |
|---|---|---|
| `pdfplumber` parser falla con formato BCP ligeramente distinto | Alta | TDD golden con fixture real desde día 1; logs estructurados con `trace_id`; fallback a `pypdf` solo para texto si tabla falla |
| Cuota Foundry 429 → análisis falla intermitente | Media | Retry inteligente (D2) reusa Extractor; UI muestra `failed` con CTA "Reintentar"; v0.2.0 considera backoff exponencial |
| Categorización inconsistente entre corridas | Media | `temperature=0` + structured output + eval F1≥0.95 detecta drift |
| Foundry no alcanzable desde local | Alta | Manual: usuario debe tener `az login` activo + `[foundry].project_endpoint` configurado. Documentado en spec/plan |
| Migration 009 rompe gestion-pdfs cerrado | Baja | Migration solo agrega tabla nueva; no toca `pdfs` ni `users`. Verificar con `alembic upgrade head` + `pytest` 92/92 |
| Polling de frontend genera carga DB excesiva | Baja | Cadencia 2s; cancel on navigate away; v0.2.0 Redis cache si latencia DB >50ms |
| Coste Foundry desproporcionado | Media | gpt-5.4-mini ~50x más barato que gpt-5.4; 1 call por análisis; cache evita re-runs; throttle diferido v0.2.0 |
| NGX Charts ↔ Angular 20 zoneless incompatibilidad | Media | Smoke test del componente al final de Capa 4 antes de cerrar; documentar versión específica `@swimlane/ngx-charts` que funciona |
| Foundry no acepta `gpt-5.4-mini` con structured output JSON Schema | Media | Probarlo en smoke real (D4 capa 2) antes de cerrar Capa 2 |
| **Merchant canonicalization drift entre `prompt_versions` no detectado por F1 macro L1** (0.1.1, H4.5) | **Alta** | `D13` + `AC-18` formalizan el contrato. Sub-fase `PR-B-hardening` exige métricas extendidas (merchant exact, stability multi-run, stability multi-mes) ANTES de activar un nuevo `PROMPT_VERSION` en runtime. Ground truth curado humano (`categorizer_ground_truth_enero_extended.json`) reemplaza la dependencia del v1 output como baseline. Tests anti-silent-degradation en parser. Critical merchants (Hospital La Solidaridad, Apple, Netflix, Smart Fit, RIMAC, recurring) tienen waiver explícito o bloquean SHIP. |

## 8. Glosario

- **Statement** — Estado de cuenta mensual (1 PDF = 1 statement).
- **Ciclo de facturación** — Período `[period_start, period_end]` extraído del header.
- **Categoría L1** — Una de las 13 enumeradas en §3.3. Cerrado.
- **Categoría L2** — String libre debajo de L1. Granularidad sin explotar enums.
- **MonthlyAnalysis** — Pydantic root model del output (header + transactions + summary).
- **AnalysisSummary** — Totales por moneda y por categoría L1 (calculado por orquestador, no por LLM).
- **`steps` JSONB** — Checkpoints livianos por nodo (D2). Permite retry inteligente.
- **`input_hash`** — SHA-256 determinístico del input de un nodo. Si cambia → ese nodo se re-ejecuta en retry.
- **Eval LLM** — Test que corre Categorizer real sobre ground truth y mide F1 ponderado.
- **Test resolver** — De `qa-e2e` (ADR-003); no se usa en backend productivo de este feature.

## 9. Implementación — capas y orden

| Capa | Output | Tests |
|---|---|---|
| **1** — Extractor TDD | `workflows/monthly_analysis/extractor.py` + Pydantic models + `pdfplumber` install | Golden test §6.1 sobre `Enero2026.PDF.pdf` |
| **2** — Categorizer LLM | `workflows/monthly_analysis/categorizer.py` + `prompts/categorizer.md` + structured output schema | Triple capa D4 (mock unit + smoke real opt + eval golden F1≥0.95) |
| **3** — Workflow + DB + Endpoints | Migration 009 + `app/analysis/repository.py` + `workflow.py` orquestador con checkpoints + `routes.py` | Integration tests con TestClient + Postgres real + mock FoundryChatClient |
| **4** — Frontend | Ruta + `AnalysisPageComponent` + `CategorySpendWidget` (Chart + List) + `TransactionsListWidget` + service polling + botón "Analizar" en `<pdfs-list>` | Karma tests para formatters; smoke manual del flow E2E |
| **5** — Cierre | `feature.yaml` released, snapshot `versions/v0.1.0/`, CHANGELOG entry, evidencias | Verificación visual + cross-check |

Orden estricto: Capa 1 antes que 2 (Categorizer necesita Extractor.output). Capa 2 antes que 3 (orquestador necesita ambos nodos). Capa 3 antes que 4 (frontend necesita endpoints). Capa 5 al final.

## 10. Referencias

- `framework-base` — `WorkflowProvider`, `FoundryProvider`, `CheckPointProvider`, `WidgetRegistry` clase (último no usado en v0.1.0).
- `auth-oauth@v0.1.2` — `CurrentUser` + GUC `app.current_user_id` (ADR-001).
- `gestion-pdfs@v0.1.0` — `pdf_id` válido + `blob_path` + `pdfs` table.
- `qa-e2e@v0.1.0` — patrón de tests integration TestClient + mock blob (modelo para nuestros tests de orquestador).
- `docs/adrs/ADR-001-rls-guc-namespace.md` — namespace GUC.
- `docs/adrs/ADR-002-testing-strategy.md` — pirámide testing.
- `CONTEXT.md` — lenguaje ubicuo y mapa de features.
- Fixture canónico: `examples/visa/Enero2026.PDF.pdf` (31 transacciones, header completo).
- [pdfplumber docs](https://github.com/jsvine/pdfplumber).
- [Microsoft Agent Framework 1.2.2](https://github.com/microsoft/agent-framework).
- [@swimlane/ngx-charts](https://github.com/swimlane/ngx-charts).

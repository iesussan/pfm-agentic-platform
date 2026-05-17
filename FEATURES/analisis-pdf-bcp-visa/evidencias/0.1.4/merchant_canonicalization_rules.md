# Merchant canonicalization rules — `analisis-pdf-bcp-visa@0.1.4`

> **Evidencia auditable** de las reglas usadas para curar
> `categorizer_ground_truth_enero_extended.json` y
> `categorizer_benchmark_febrero.json` durante la sub-fase
> `PR B hardening/eval` (`plan@0.1.5 §7.11`).
>
> Estas reglas formalizan el contrato `D13` + `AC-18` de `spec@0.1.1`.
> Trazabilidad para revisión humana y para futuros cambios de prompt
> (`v3`, `v4`).

**Versión:** 1  
**Fecha:** 2026-05-17  
**Decisión:** D-hard-4 (curación híbrida)  
**Aplica a:** Enero 2026 + Febrero 2026  
**Estado del runtime cuando se escribió:** `PROMPT_VERSION="v1"` (commit `chore` 968c549).

---

## 1. Principios generales

1. **Title Case** por defecto: `"Galax Market"`, no `"galax market"` ni `"GALAX MARKET"`.
2. **Preservar marcas comerciales oficiales** tal como la marca las usa: `"KFC"`, `"BCP"`, `"PROMART"` (cuando la marca es ALL CAPS), `"SISOL"` (sigla institucional), `"Netflix"`, `"Apple"`, `"Airbnb"`.
3. **Expandir abreviaturas obvias del banco/recibo**, no de la marca:
   - `HOSP` → `Hospital`
   - `LAB` → `Laboratorio` (singular) o `Laboratorios` (cuando la marca usa plural, e.g. `Laboratorios ROE`)
   - `POLICLINICO` → `Policlínico` (acento)
   - `SUPERM` → eliminar (es genérico de Metro/Tottus/Plaza Vea)
4. **Strip de gateways y prefijos opacos** que no son el merchant real:
   - `IZI*<MERCHANT>` → `<MERCHANT>` (IZI es procesador de pagos).
   - `EBN*<MERCHANT>` → `<MERCHANT>` (EBN es procesador).
   - `IKF <merchant>` → mapear a la marca real cuando se reconoce (ej: `IKF 978 → KFC`).
5. **Strip de prefijos numéricos de sucursal**: `133 PVEA GUARDIA CIVIL` → `Plaza Vea Guardia Civil`, `MFAA07 HUAYLAS METRO` → `Metro Huaylas`.
6. **Strip de sufijos geográficos genéricos**: ` LIMA PE`, ` PE`, ` CA`, ` GB` (códigos país/ciudad del POS o tarjeta).
7. **Strip de números de contacto / IDs internos**: `APPLE.COM/BILL 866-712-7753 CA` → `Apple`. `AIRBNB * HMBZAYKDSR 511-708-9777 GB` → `Airbnb`.
8. **Anti-fragmentación**: dos descripciones distintas del mismo merchant deben canonicalizarse al MISMO string:
   - `SMARTFIT FAISANES`, `Smart Fit Peru MIRAFLORES`, `SMARTFIT GUARDIA CIVIL` → todos `"Smart Fit"`.
   - `HOSP LA SOLIDARIDAD CH`, `HOSP LA SOLIDARIDAD` → `"Hospital La Solidaridad"`.
9. **No inventar merchants no presentes en la descripción**. Si la descripción no permite identificar el merchant real, marcar `review_status: needs_human_review` con `review_reason` específico.
10. **Stripping de city del merchant_normalized**: la ciudad va al campo `city`, no al merchant. Excepción: cuando la sucursal es parte fija del nombre comercial reconocible (ej: el ground truth Enero usa `"Metro Huaylas"`, `"Metro Matellini"` — convención inherited preservada).

## 2. Convenciones preservadas del ground truth Enero existente

El ground truth `categorizer_ground_truth.json` (Enero, 31 tx) ya estaba
curado humanamente. Esta sub-fase **preserva** sus convenciones para
mantener consistency intra-feature:

| Convención inherited | Ejemplo |
|---|---|
| Metro con sufijo de sucursal | `Metro Huaylas`, `Metro Matellini`, `Metro Real Guardia`, `Metro Guardia Peruana` |
| Plaza Vea con sufijo de sucursal | `Plaza Vea Guardia Civil` |
| Smart Fit **sin** sufijo | `Smart Fit` (anti-fragmentación) |
| Galax Market sin sufijo | `Galax Market` |
| Gateways stripped | `EBN*NETFLIX → Netflix`, `IZI*CHORRISALUD → Chorrisalud` |
| Hospital expandido | `HOSP LA SOLIDARIDAD CH → Hospital La Solidaridad` |
| Sigla institucional preservada | `POLICLINICO SISOL CHOR → Policlínico SISOL` |
| Laboratorios con S | `LABORATORIOS ROE → Laboratorios ROE` |
| Apple URL stripped | `APPLE.COM/BILL ... → Apple` |
| Airbnb stripped | `AIRBNB * ... → Airbnb` |

> Nota: la inconsistencia entre Metro (con sufijo) y Smart Fit (sin
> sufijo) es **intencional según la curación humana original**. Metro
> tiene 5+ sucursales con identidad distinta (Matellini, Huaylas,
> Real Guardia, Guardia Peruana), y agruparlas en `"Metro"` perdería
> granularidad. Smart Fit tiene 3 sucursales que se tratan como una
> sola marca. Esta convención se preserva para Febrero. Si en el
> futuro se decide unificar (todo `"Metro"` plano), debe hacerse en
> un cambio explícito de `spec@0.1.x` y aplicarse retroactivamente
> al historial.

## 3. Reglas específicas por dominio

### 3.1 Alimentación

- `Galax Market` → categoría `Alimentación / Bodega`.
- `Metro <sucursal>` (códigos `MF*`, `SUPERM METRO`) → `Alimentación / Supermercado`.
- `Plaza Vea <sucursal>` (código `PVEA`, prefijo `133`) → `Alimentación / Supermercado`.
- `Mercado Santa María` (de `IZI*MERCADO SANTA MARI`) → `Alimentación / Mercado` (Febrero, needs_human_review pendiente verificación).

### 3.2 Salud + Bienestar

`Salud` y `Bienestar` son **enums L1 separados**. Convención inherited:

- Hospitales, policlínicos, consultas médicas, farmacias, laboratorios → `Salud`.
- Gimnasios (`Smart Fit`) → `Bienestar`.
- `Smart Fit` L2 = `Gimnasio`.
- `Hospital La Solidaridad`, `Policlínico SISOL`, `Chorrisalud`, `Instituto Neurometabólico`, `Hospital`-anything → `Salud / Consulta médica`.
- `Laboratorios ROE` → `Salud / Laboratorio clínico`.
- `Farma Solutions`, `Inkafarma`, `Mifarma`, `Boticas y Salud` → `Salud / Farmacia`.

### 3.3 Restaurantes y comida rápida

- `KFC` (cualquier código `IKF*`) → `Restaurantes / Fast food`.
- Cadenas tipo Bembos, Pardo's, etc. → `Restaurantes / <tipo>` (no en este release).

### 3.4 Suscripciones

- `Netflix` (incluso con prefijo `EBN*`) → `Suscripciones / Streaming video`.
- `Apple` (de `APPLE.COM/BILL`) → `Suscripciones / Apps y servicios digitales`.

### 3.5 Viajes

- `Airbnb` (de `AIRBNB * <code> <phone> <country>`) → `Viajes / Alojamiento`.

### 3.6 Hogar y servicios

- `Promart` → `Hogar y servicios / Ferretería`.
- `Ferreinka` (necesita confirmación humana — ver §4) → `Hogar y servicios / Ferretería` si se confirma que es ferretería.
- `Rímac` (de `RIMAC REC VH USD`) → `Hogar y servicios / Seguro` (D-inv-6).

### 3.7 Cargos bancarios

- `PAGO BANCA MOVIL` → `BCP Banca Móvil` → `Cargos bancarios / Pago tarjeta`.
- `PAGO A CTA/C.MEN` → `BCP` → `Cargos bancarios / Pago tarjeta` (modalidad alternativa de pago).

## 4. Decisiones humanas TBH.12 (batch 5/5 — CLOSED)

Todas las decisiones de canonicalización ambigua se cerraron en una
sesión única `ask_user` consolidada (D-hard-4: no tx-by-tx). El estado
final de ambos fixtures es `all_approved: true`.

### Q1 — `FARMA SOLUTIONS Santiago de S PE` (Enero #8, #10)

- **Decisión humana:** preservar canon inherited `"Farma Solutions"` (con espacio).
- **L1/L2:** `Salud / Farmacia`.
- **city:** `Santiago de Surco` (expandido desde "Santiago de S" truncado por el POS).
- **Aplicado a:** Enero #8, #10.

### Q2 — `CHORIILLOS SALUD LIMA PE` (Febrero #10)

- **Decisión humana:** consolidar bajo `"Chorrisalud"`.
- **Justificación textual del humano:**
  - `CHORIILLOS SALUD` y `IZI*CHORRISALUD` comparten dominio semántico, ubicación, patrón de nombre y contexto médico;
  - el gateway IZI no debe fragmentar merchant identity;
  - la doble I en `CHORIILLOS` parece OCR/typing noise, no merchant distinto;
  - consolidar bajo un único merchant estable mejora el downstream PFM (aggregations, recurring detection).
- **L1/L2:** `Salud / Consulta médica`.
- **city:** `Lima`.
- **Aplicado a:** Febrero #10 (y #11 ya estaba como `Chorrisalud` por regla IZI* strip).

### Q3 — `FERREINKA Chorrillos PE` (Febrero #12, #20)

- **Decisión humana:** ferretería local `"Ferreinka"`.
- **Justificación textual del humano:**
  - el prefijo `FERRE-*` en Perú normalmente refiere a ferretería;
  - montos 54.80 / 67.60 PEN son coherentes con compras pequeñas hogar/ferretería;
  - si fuera Inkafarma el patrón esperable sería `INKAFARMA`, `INKA FARMA`, `MIFARMA`, `BOTICAS*`;
  - el sufijo `INKA` por sí solo no es suficiente para asumir farmacia.
- **L1/L2:** `Hogar y servicios / Ferretería`.
- **city:** `Chorrillos`.
- **Aplicado a:** Febrero #12, #20.

### Q4 — `IZI*MERCADO SANTA MARI LIMA PE` (Febrero #16)

- **Decisión humana:** `"Mercado Santa María"` (truncamiento POS expandido).
- **Justificación textual del humano:**
  - IZI* debe strippearse como gateway;
  - "MERCADO SANTA MARI" claramente parece truncamiento de "Mercado Santa María";
  - monto 80 PEN coherente con compra de alimentos tradicional;
  - L2 `Mercado` preserva mejor semántica PFM que `Bodega`;
  - sin evidencia para asumir minimarket específico.
- **L1/L2:** `Alimentación / Mercado`.
- **city:** `Lima`.

### Q5 — `VIA MIX CHORRILLOS LIMA PE` (Febrero #18)

- **Decisión humana:** centro comercial `"Víamix La Campiña"`.
- **Justificación textual del humano:**
  - evidencia "Centro Comercial Víamix La Campiña" identifica el merchant como centro comercial;
  - no es restaurante ni transporte;
  - para PFM lo más estable es canonicalizar el lugar como merchant.
- **L1/L2:** `Compras / Centro comercial`.
- **city:** `Chorrillos`.

> Casos #7, #17, #25 Febrero (Metro Matellini, Metro Guardia Peruana,
> Policlínico SISOL) NO requirieron review humano — auto-aprobados por
> coincidencia con curación inherited Enero.

## 5. Decisiones cerradas durante la curación

- **D-inv-6** (cerrada, plan@0.1.5 §7.11, sesión grilling 2026-05-17):
  `RIMAC REC VH USD` → `Hogar y servicios / Seguro`. NO
  `Cargos bancarios / Seguro` (reservado para cargos propios del banco).
  `Seguro vehicular` como L2 específica diferido a v0.2.0.
- **TBH.12-Q1..Q5** (todas cerradas en batch único, 2026-05-17): ver §4.

## 6. Reglas de no-degradación (input a tests anti-silent-degradation TBH.21)

- Si el prompt v_new produce `merchant_normalized` distinto al expected
  curado, el test debe detectarlo. F1 macro L1 NO es suficiente.
- Si el prompt v_new mantiene `merchant_normalized` original pero
  cambia el casing (`Hospital La Solidaridad` → `HOSP LA SOLIDARIDAD`),
  el test debe detectarlo.
- Si el prompt v_new produce `merchant_normalized = ""` o `None` para
  un merchant que sí tenía canon en v_prev, el test debe detectarlo.
- Si el prompt v_new fragmenta un merchant antes unificado
  (`Smart Fit` → `Smart Fit Faisanes` + `Smart Fit Miraflores`), el
  test debe detectarlo.
- Cualquier cambio de canon en **critical merchants** (RIMAC, Apple,
  Netflix, Smart Fit, Hospital La Solidaridad, recurring supermarkets)
  bloquea SHIP salvo waiver humano explícito.

## 7. Referencias

- `spec@0.1.1 §3.3.1` — downstream impact PFM.
- `spec@0.1.1 §4 D13` — contrato auditable.
- `spec@0.1.1 §6.3 AC-18` — gate extendido.
- `plan@0.1.5 §7.11` — sub-fase activa.
- `tasks@0.1.3 Capa PR-B-Hardening` — TBH.9, TBH.10, TBH.11.
- `categorizer_ground_truth.json` — base inherited curada humanamente para Enero.
- `extractor_febrero_golden.json` — raw determinístico Febrero (TBH.8).

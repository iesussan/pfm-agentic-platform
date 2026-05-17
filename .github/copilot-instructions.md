# Spec-Driven Development — Flujo alineado para revisión y prueba

> Versión refinada para validar en el proyecto.
>
> Objetivo: simplificar la operación diaria de Spec-Driven Development usando un flujo fácil de recordar, sin perder trazabilidad, control de alcance, evidencias, versionado semántico, revisión crítica ni snapshots inmutables.

---

## 1. Principio operativo

La metodología se expresa como un flujo lineal con siete fases:

```text
SPEC → PLAN → TASKS → CODE → TEST → REVIEW → SHIP
```

Cada fase tiene una salida verificable. Ninguna fase posterior debe ejecutarse si la fase anterior no está completa, aprobada o explícitamente justificada por una excepción controlada.

Regla central:

> No se escribe código hasta que exista una `spec.md` aprobada, un `plan.md` aprobado y un `tasks.md` aprobado, salvo en el flujo controlado de hotfix.

La metodología optimiza por:

```text
claridad → trazabilidad → verificabilidad → entrega
```

No por velocidad aparente.

---

## 2. Mapeo con artefactos del repositorio

| Fase | Artefacto principal | Propósito | Estado mínimo para avanzar |
|---|---|---|---|
| `SPEC` | `spec.md` | Definir qué debe hacer el sistema, por qué y cómo se acepta | `spec.status: approved` |
| `PLAN` | `plan.md` | Definir cómo se implementará técnicamente | `plan.status: approved` |
| `TASKS` | `tasks.md` | Convertir el plan en trabajo accionable y verificable | `tasks.status: approved` |
| `CODE` | Código fuente, configuración o documentación | Ejecutar únicamente las tasks aprobadas | tasks requeridas implementadas |
| `TEST` | Tests, logs, fixtures, reportes o screenshots | Validar comportamiento y recolectar evidencia | evidencia suficiente registrada |
| `REVIEW` | DoD, trazabilidad, hallazgos, versionado y skills | Confirmar que el release puede cerrarse | `feature.status: verified` |
| `SHIP` | `CHANGELOG.md` + `versions/vX.Y.Z/` | Cerrar release con snapshot inmutable | `feature.status: released` |

---

## 3. Estructura obligatoria del feature

Todo feature vive dentro de `/FEATURES`:

```text
/FEATURES/<nombre-feature>/
├── feature.yaml
├── spec.md
├── plan.md
├── tasks.md
├── CHANGELOG.md
├── fixtures/
├── evidencias/
└── versions/
    └── vX.Y.Z/
        ├── feature.yaml
        ├── spec.md
        ├── plan.md
        ├── tasks.md
        ├── CHANGELOG.md
        ├── manifest.yaml
        └── evidencias/
```

Reglas:

- `<nombre-feature>` debe estar en `kebab-case`.
- El feature debe ser autocontenido.
- `fixtures/` se usa para golden data cuando aplique.
- `evidencias/` contiene la prueba de que el release fue validado.
- `versions/` solo contiene snapshots cerrados e inmutables.
- Datos compartidos por dominio deben vivir fuera del feature y ser referenciados explícitamente desde la spec.

---

## 4. Modelo de estados

### 4.1 Estado global del feature

El estado global vive en `feature.yaml`.

```yaml
feature: <nombre-feature>
release: X.Y.Z
status: draft | approved | in_progress | implemented | verified | released | deprecated
artifacts:
  spec: X.Y.Z
  plan: X.Y.Z
  tasks: X.Y.Z
last_updated: YYYY-MM-DD
```

| Estado | Significado |
|---|---|
| `draft` | El feature está siendo definido. No se permite implementación. |
| `approved` | Spec, plan y tasks están aprobados. Se permite iniciar implementación. |
| `in_progress` | Hay implementación en curso. |
| `implemented` | Las tasks requeridas fueron implementadas. Falta verificación completa. |
| `verified` | Tests, criterios de aceptación y evidencias fueron validados. |
| `released` | Changelog actualizado y snapshot inmutable creado. |
| `deprecated` | Feature obsoleto o reemplazado. |

Transición esperada:

```text
draft → approved → in_progress → implemented → verified → released
```

`deprecated` puede aplicarse desde cualquier estado mediante decisión explícita y documentada.

### 4.2 Estado de artefactos

Cada `spec.md`, `plan.md` y `tasks.md` usa:

```yaml
status: draft | approved | superseded | deprecated
```

| Estado | Significado |
|---|---|
| `draft` | Artefacto en construcción. |
| `approved` | Artefacto válido para avanzar. |
| `superseded` | Artefacto reemplazado por una versión posterior. |
| `deprecated` | Artefacto obsoleto por decisión explícita. |

Regla:

> `implemented` no es estado de artefacto. La implementación pertenece al estado global del feature y al estado individual de las tasks.

### 4.3 Estado de tasks

Cada task dentro de `tasks.md` usa:

```text
todo | in_progress | done | blocked | skipped
```

| Estado | Significado |
|---|---|
| `todo` | Task definida pero no iniciada. |
| `in_progress` | Task en ejecución. |
| `done` | Task completada y verificada según su criterio. |
| `blocked` | Task bloqueada por dependencia, decisión o falta de información. |
| `skipped` | Task omitida con justificación explícita. |

---

## 5. Flujo detallado

## 5.1 SPEC

### Objetivo

Definir el contrato del cambio antes de diseñar o implementar.

### Entrada

- Solicitud del usuario, issue, bug report, necesidad de negocio o cambio técnico.
- Contexto existente del repositorio.
- ADRs o documentación técnica aplicable.

### Acciones

1. Clasificar la solicitud:
   - `feature`
   - `change-request`
   - `bugfix`
   - `hotfix`
   - `refactor`
   - `documentation`
   - `test-only`
   - `infrastructure`
   - `investigation`
   - `adr`
   - `maintenance`
2. Crear o actualizar `/FEATURES/<nombre-feature>/feature.yaml`.
3. Crear o actualizar `/FEATURES/<nombre-feature>/spec.md`.
4. Definir alcance incluido y excluido.
5. Definir criterios de aceptación `AC-*`.
6. Definir escenarios Given / When / Then o golden data.
7. Registrar decisiones cerradas `D*`.
8. Definir evidencia requerida.
9. Aplicar `grill-me` cuando haya incertidumbre conceptual antes de formalizar la spec.
10. Aplicar `grill-with-docs` antes de aprobar una nueva spec o un cambio `MAJOR`.

### Salida

`spec.md` aprobado.

### Criterios de aprobación

Una spec solo puede pasar a `approved` si incluye al menos una forma verificable de validación:

- golden data para lógica determinística;
- Given / When / Then para flujos, UX o integración;
- justificación explícita cuando ninguna de las anteriores aplique;
- evidencia alternativa definida.

Además:

- debe declarar alcance incluido y excluido;
- debe tener criterios de aceptación identificables;
- debe declarar decisiones cerradas cuando existan;
- debe declarar riesgos conocidos;
- debe indicar evidencia requerida;
- debe haber pasado por `grill-with-docs` cuando sea una nueva spec o cambio `MAJOR`.

### Plantilla mínima

```markdown
---
feature: <nombre-feature>
artifact: spec
version: X.Y.Z
status: draft | approved | superseded | deprecated
depends_on:
  - adr-NNN # opcional
---

# Spec: <nombre-feature>

## 1. Objetivo

## 2. Contexto

## 3. Alcance

### Incluye

### No incluye

## 4. Contrato funcional

## 5. Contrato técnico general

## 6. Criterios de aceptación

### AC-001
Given ...
When ...
Then ...

## 7. Validaciones

## 8. Errores esperados

## 9. Golden data o escenarios ejecutables

## 10. Decisiones cerradas

| D-id | Decisión | Justificación | Versión |
|---|---|---|---|
| D1 | ... | ... | spec@X.Y.Z |

## 11. Riesgos conocidos

## 12. Evidencia requerida

## 13. Resultado de grilling

- Skill aplicado: grill-with-docs | No aplica
- Observaciones:
- Cambios realizados:
- Decisiones generadas:
```

---

## 5.2 PLAN

### Objetivo

Traducir la spec aprobada en una estrategia técnica concreta.

### Entrada

- `spec.md` en `status: approved`.
- Guías técnicas internas si existen.
- ADRs aplicables.

### Acciones

1. Leer la spec aprobada.
2. Identificar componentes impactados.
3. Definir estrategia de implementación.
4. Definir estrategia de pruebas.
5. Identificar riesgos y mitigaciones.
6. Identificar dependencias internas o externas.
7. Definir impacto en datos, configuración, seguridad u operación.
8. Definir impacto en despliegue, observabilidad o rollback, si aplica.
9. Registrar restricciones técnicas.
10. Aplicar `grill-me` si el enfoque técnico tiene incertidumbre relevante.

### Salida

`plan.md` aprobado.

### Criterios de aprobación

Un plan solo puede pasar a `approved` si declara:

- referencia exacta a `spec@X.Y.Z`;
- componentes impactados;
- estrategia técnica;
- estrategia de pruebas;
- riesgos y mitigaciones;
- dependencias;
- impacto en datos, configuración, seguridad, despliegue u operación, si aplica;
- restricciones técnicas;
- supuestos relevantes;
- decisiones técnicas que no requieran ADR.

### Plantilla mínima

```markdown
---
feature: <nombre-feature>
artifact: plan
version: X.Y.Z
status: draft | approved | superseded | deprecated
depends_on:
  - spec@X.Y.Z
  - adr-NNN # opcional
---

# Plan de implementación

## 1. Contexto

## 2. Alcance técnico

## 3. Componentes impactados

## 4. Estrategia de implementación

## 5. Estrategia de pruebas

## 6. Riesgos y mitigaciones

## 7. Dependencias y restricciones

## 8. Impacto operativo

## 9. Hallazgos operativos

## 10. Resultado de grilling técnico

- Skill aplicado: grill-me | No aplica
- Observaciones:
- Cambios realizados:
```

---

## 5.3 TASKS

### Objetivo

Convertir el plan en trabajo pequeño, ordenado, trazable y verificable.

### Entrada

- `plan.md` en `status: approved`.
- `spec.md` en `status: approved`.

### Acciones

1. Crear tasks pequeñas y accionables.
2. Asociar cada task con una fuente:
   - `AC-*`
   - `D*`
   - `H*`
   - ADR
   - requerimiento documental explícito
3. Definir criterio de verificación por task.
4. Definir evidencia esperada por task.
5. Ordenar tasks según dependencias.
6. Incluir tareas de pruebas y evidencia.
7. Incluir tareas de documentación, changelog y snapshot cuando correspondan.

### Salida

`tasks.md` aprobado.

### Criterios de aprobación

`tasks.md` solo puede pasar a `approved` si:

- cada task es accionable;
- cada task tiene criterio de verificación;
- cada task tiene fuente trazable;
- el orden de ejecución es claro;
- no incluye trabajo fuera del scope;
- las tasks son verificables de forma independiente;
- incluye tareas de test y evidencia cuando el cambio lo requiera;
- incluye tareas de documentación y cierre cuando apliquen.

### Plantilla mínima

```markdown
---
feature: <nombre-feature>
artifact: tasks
version: X.Y.Z
status: draft | approved | superseded | deprecated
depends_on:
  - spec@X.Y.Z
  - plan@X.Y.Z
---

# Tasks

| ID | Task | Fuente | Criterio de verificación | Estado | Evidencia |
|---|---|---|---|---|---|
| T1 | ... | AC-001 | ... | todo | pendiente |
```

---

## 5.4 CODE

### Objetivo

Implementar únicamente lo definido en tasks aprobadas.

### Entrada

- `feature.yaml` en `status: approved`.
- `spec.md` aprobado.
- `plan.md` aprobado.
- `tasks.md` aprobado.

### Acciones

1. Marcar `feature.yaml` como `in_progress`.
2. Ejecutar tasks en orden.
3. Actualizar estado de tasks.
4. Mantener mínimo cambio viable.
5. No modificar contratos públicos sin bump semántico.
6. No agregar dependencias sin justificación documentada.
7. No mezclar features.
8. Aplicar `tdd` cuando se implemente lógica determinística.
9. Si aparece un hallazgo operativo, detener implementación especulativa y documentarlo antes del fix.

### Salida

Tasks requeridas implementadas.

### Criterios para avanzar a TEST

- Todas las tasks requeridas están en `done`, o justificadas como `skipped`.
- Los cambios tienen trazabilidad.
- No hay trabajo fuera del scope aprobado.
- Los hallazgos fueron documentados.
- El uso de `tdd` fue registrado cuando aplicó.
- `feature.yaml` puede marcarse como `implemented`.

---

## 5.5 TEST

### Objetivo

Validar el comportamiento implementado y recolectar evidencia.

### Entrada

- Código o cambios implementados.
- Criterios de aceptación.
- Estrategia de pruebas del plan.
- Evidencia requerida por la spec.

### Acciones

1. Ejecutar tests automatizados disponibles.
2. Ejecutar validaciones manuales si aplica.
3. Validar golden data cuando aplique.
4. Validar Given / When / Then cuando aplique.
5. Registrar reportes, logs, screenshots o resultados.
6. Documentar validaciones no ejecutadas, motivo y riesgo.
7. Confirmar que los tests derivados de `tdd` están verdes cuando aplique.

### Salida

Evidencia registrada en `/FEATURES/<nombre-feature>/evidencias/`.

### Evidencia por tipo de cambio

| Tipo de cambio | Evidencia requerida |
|---|---|
| Lógica determinística | Tests + golden data con valores exactos |
| API o integración | Tests de contrato, integración o evidencia equivalente |
| UX o flujo end-to-end | E2E, screenshots, grabación o logs de sesión |
| Infraestructura | Plan, dry-run, logs de despliegue o validación equivalente |
| Documentación | Revisión de consistencia |
| Hotfix | Reproducción del bug, fix verificado y prueba de no regresión razonable |
| Refactor | Pruebas existentes verdes y evidencia de no cambio funcional |

---

## 5.6 REVIEW

### Objetivo

Verificar que el release está completo, trazable, consistente y listo para cerrarse.

### Entrada

- Artefactos aprobados.
- Implementación finalizada.
- Evidencias recolectadas.
- Hallazgos documentados.
- Versiones propuestas para el release.

### Acciones

1. Ejecutar la Definition of Done consolidada.
2. Revisar cumplimiento de cada `AC-*`.
3. Revisar trazabilidad de cambios contra tasks, decisiones, hallazgos o ADRs.
4. Revisar hallazgos operativos.
5. Revisar si algún hallazgo obliga bump `PATCH`, `MINOR` o `MAJOR`.
6. Revisar que no haya cambios fuera del scope.
7. Revisar que las evidencias sean suficientes.
8. Revisar que los skills obligatorios aplicables fueron usados o justificados.
9. Marcar `feature.yaml` como `verified` si todo está conforme.

### Checklist de REVIEW

```markdown
## Review checklist

- [ ] Spec aprobada.
- [ ] Plan aprobado.
- [ ] Tasks aprobadas.
- [ ] Todas las tasks requeridas están `done` o justificadas como `skipped`.
- [ ] Cada cambio tiene trazabilidad hacia `AC-*`, `T*`, `D*`, `H*` o ADR.
- [ ] Cada `AC-*` fue validado.
- [ ] Tests o evidencias fueron registrados.
- [ ] Hallazgos operativos fueron documentados.
- [ ] Versionado semántico revisado.
- [ ] No hay cambios fuera del scope.
- [ ] Skills obligatorios aplicables usados o justificados como `No aplica`.
- [ ] Salidas de skills trazadas cuando produjeron decisiones, hallazgos, tasks o evidencia.
- [ ] Riesgos pendientes documentados.
- [ ] Feature marcado como `verified`.
```

### Salida

`feature.yaml` en `status: verified`.

---

## 5.7 SHIP

### Objetivo

Cerrar el release de forma auditable e inmutable.

### Entrada

- `feature.yaml` en `status: verified`.
- Evidencias registradas.
- Versiones finales de artefactos.

### Acciones

1. Actualizar `CHANGELOG.md`.
2. Crear `versions/vX.Y.Z/`.
3. Copiar artefactos finales al snapshot:
   - `feature.yaml`
   - `spec.md`
   - `plan.md`
   - `tasks.md`
   - `CHANGELOG.md`
   - `evidencias/`
4. Crear `manifest.yaml`.
5. Marcar `feature.yaml` como `released`.

### Plantilla de manifest

```yaml
feature: <nombre-feature>
release: X.Y.Z
created_at: YYYY-MM-DD
artifacts:
  spec: X.Y.Z
  plan: X.Y.Z
  tasks: X.Y.Z
status_at_snapshot: released
evidence:
  - evidencias/<archivo-o-carpeta>
```

### Salida

Release cerrado y snapshot inmutable creado.

---

## 6. Flujo compacto para Copilot

Cuando Copilot trabaje en el repositorio, debe seguir este orden:

```text
1. Clasificar solicitud
2. Descubrir estructura real del repositorio
3. Ubicar o crear feature en /FEATURES
4. SPEC: crear o actualizar spec.md
5. PLAN: crear o actualizar plan.md
6. TASKS: crear o actualizar tasks.md
7. CODE: implementar tasks aprobadas
8. TEST: ejecutar validaciones y guardar evidencia
9. REVIEW: validar DoD, trazabilidad, versionado y skills
10. SHIP: changelog, snapshot y estado released
```

Regla práctica:

> Si Copilot no puede determinar en qué fase está, debe detenerse y declarar el siguiente paso correcto dentro del flujo.

---

## 7. Skills obligatorios del proyecto

Estos skills son parte del flujo operativo y deben invocarse cuando aplique.

| Skill | Cuándo se invoca | Fase principal | Resultado esperado |
|---|---|---|---|
| `grill-me` | Cuando una idea, diseño, enfoque o plan necesita presión crítica antes de formalizarse. | `SPEC` / `PLAN` | Ambigüedades detectadas, supuestos explícitos y alternativas evaluadas. |
| `grill-with-docs` | Antes de aprobar una nueva `spec.md` o cualquier cambio `MAJOR`. | `SPEC` / `REVIEW` | Spec presionada contra criterios, decisiones, riesgos, ADRs y documentación existente. |
| `tdd` | Al implementar lógica determinística. | `CODE` / `TEST` | Test con valor exacto antes del código de producción. |

### 7.1 Reglas de uso

- `grill-me` se usa cuando hay incertidumbre conceptual antes de formalizar una decisión.
- `grill-with-docs` es obligatorio antes de aprobar una nueva spec o un cambio `MAJOR`.
- `tdd` es obligatorio para lógica determinística, parsers, validadores, cálculos, transformaciones o reglas de negocio puras.
- Si un skill no aplica, debe declararse como `No aplica` durante `REVIEW`.
- Las salidas de los skills siguen las reglas generales de trazabilidad:
  - decisiones → `spec.md` o ADR;
  - hallazgos → `plan.md`;
  - trabajo ejecutable → `tasks.md`;
  - pruebas, reportes o capturas → `evidencias/`.

### 7.2 Evidencia mínima por skill

| Skill | Evidencia mínima |
|---|---|
| `grill-me` | Resumen de preguntas críticas, supuestos resueltos y decisión tomada. |
| `grill-with-docs` | Lista de observaciones, cambios aplicados a la spec o ADRs generadas. |
| `tdd` | Test fallando primero cuando sea viable, test verde final y evidencia de ejecución. |

---

## 8. Definition of Done consolidada

Un release solo puede cerrarse cuando se cumplan todos los puntos aplicables:

- `feature.yaml` existe y referencia versiones exactas de artefactos.
- `spec.md` está aprobado.
- `plan.md` está aprobado.
- `tasks.md` está aprobado.
- Todas las tasks requeridas están `done` o justificadas como `skipped`.
- Cada task tiene evidencia o criterio validado.
- Cada `AC-*` fue validado.
- Tests automatizados están verdes cuando aplique.
- Evidencias están registradas.
- Hallazgos operativos están documentados.
- Versionado semántico fue revisado.
- Skills obligatorios aplicables fueron usados o justificados.
- `CHANGELOG.md` fue actualizado.
- Snapshot inmutable fue creado en `versions/vX.Y.Z/`.
- `feature.yaml` está en `status: released`.

---

## 9. Reglas anti-desviación

Está prohibido:

- implementar sin spec, plan y tasks aprobadas;
- inventar rutas, comandos, dependencias o contratos;
- modificar múltiples features en un mismo cambio;
- agregar dependencias sin justificación;
- cambiar contratos externos sin bump semántico;
- cerrar un release sin evidencia;
- crear snapshot antes de verificar;
- modificar snapshots existentes;
- mezclar refactor con cambio funcional si no está declarado;
- ocultar hallazgos encontrados durante implementación;
- omitir skills obligatorios cuando aplican.

---

## 10. Manejo de hallazgos operativos

Todo hallazgo descubierto durante `CODE`, `TEST` o `REVIEW` debe registrarse antes de corregirse.

Ubicación recomendada:

```text
plan.md → Hallazgos operativos
```

Plantilla:

```markdown
### H<N>.<M> Nombre del hallazgo

- Síntoma:
- Causa raíz:
- Fix verificado:
- Evidencia:
- Impacto en contrato: none | patch | minor | major
```

Reglas:

- Si no cambia contrato, se corrige dentro del mismo release.
- Si agrega comportamiento retrocompatible, requiere bump `MINOR`.
- Si cambia contrato externo, requiere bump `MAJOR`.
- Si contradice una decisión cerrada, requiere nueva decisión en spec.
- Si bloquea validación o release, debe quedar como riesgo pendiente o impedir `SHIP`.

---

## 11. Versionado

Cada artefacto versiona de forma independiente:

```yaml
spec: X.Y.Z
plan: X.Y.Z
tasks: X.Y.Z
```

El feature tiene un release global:

```yaml
release: X.Y.Z
```

Reglas:

- `plan.md` depende de una versión exacta de `spec.md`.
- `tasks.md` depende de versiones exactas de `spec.md` y `plan.md`.
- El snapshot se guarda bajo la versión global del feature.
- Una nueva `MAJOR` de spec obliga a revisar plan y tasks.
- El release global representa el conjunto cerrado de versiones de `spec`, `plan` y `tasks`.

Criterios de bump:

| Cambio | Bump |
|---|---|
| Redacción, aclaración o cambio interno sin contrato | `PATCH` |
| Nuevo comportamiento retrocompatible | `MINOR` |
| Cambio de contrato externo o reversión de decisión publicada | `MAJOR` |

---

## 12. ADRs cross-feature

Las decisiones que trascienden un feature viven en:

```text
/docs/adrs/ADR-NNN-titulo.md
```

Una ADR se crea cuando la decisión:

- afecta convenciones globales;
- afecta arquitectura, seguridad, observabilidad, despliegue, contratos o gobierno técnico;
- sería duplicada textualmente en dos o más specs;
- cambia una regla transversal del repositorio;
- establece una decisión con impacto más allá de un feature.

Formato mínimo:

```markdown
# ADR-NNN: Título

## Estado
proposed | accepted | superseded | deprecated

## Contexto

## Decisión

## Consecuencias

## Features afectados
- FEATURES/<feature-a>/spec.md
- FEATURES/<feature-b>/spec.md
```

Regla de PR:

- Un PR de ADR cross-feature puede tocar `/docs/adrs/` y referencias `depends_on` de múltiples specs.
- Ese PR no debe incluir implementación funcional de múltiples features.
- La implementación derivada de la ADR debe ir en PRs separados por feature.

---

## 13. Flujo controlado de hotfix

Un hotfix permite documentación compacta, no ausencia de documentación.

Ubicación:

```text
/FEATURES/hotfix-<descripcion-corta>/
```

Requisitos mínimos:

- `spec.md` con síntoma, comportamiento esperado y criterio de validación.
- `plan.md` con causa probable, estrategia de fix y riesgo.
- `tasks.md` con pasos mínimos verificables.
- Evidencia de reproducción o validación.
- Changelog actualizado.
- Snapshot al cierre.

Reglas:

- Si el hotfix cambia contrato externo, requiere bump `MAJOR` del feature afectado o una nueva spec compatible.
- Si pertenece claramente a un feature existente, debe referenciarlo.
- Si deja deuda documental, debe crearse una task posterior para consolidarlo en el feature correspondiente.

---

## 14. Protocolo de respuesta final

Al finalizar una intervención, Copilot debe responder:

```markdown
## Resumen
- ...

## Clasificación
- Tipo de solicitud: ...
- Feature: ...
- Release: ...

## Fase SDD
- Fase ejecutada: SPEC | PLAN | TASKS | CODE | TEST | REVIEW | SHIP
- Siguiente fase: ...

## Archivos modificados
- `ruta/archivo`: motivo

## Validación
- Comando ejecutado:
- Resultado:
- Evidencia:

## Trazabilidad
- Tasks:
- ACs:
- Hallazgos:
- ADRs:
- Skills aplicados:

## Riesgos o pendientes
- ...
```

Si no modificó archivos, debe decirlo explícitamente.

Si no pudo ejecutar validaciones, debe declarar:

- qué validación intentó o habría ejecutado;
- por qué no pudo ejecutarla;
- qué riesgo queda;
- qué evidencia alternativa existe.

---

## 15. Modo piloto para probar esta versión

Para probar esta metodología sin fricción, usar este modo durante las primeras iteraciones.

### 15.1 Reglas del piloto

- Aplicar el flujo completo a features nuevos.
- Para cambios pequeños, permitir spec/plan/tasks compactos, pero no omitirlos.
- Medir si las fases son claras para humanos y Copilot.
- Registrar fricciones como hallazgos de metodología.
- No modificar snapshots una vez creados.
- Revisar si los skills aportan valor o si requieren ajuste de invocación.

### 15.2 Métricas de prueba

Durante el piloto, evaluar:

| Métrica | Pregunta |
|---|---|
| Claridad | ¿El equipo entiende en qué fase está el trabajo? |
| Trazabilidad | ¿Cada cambio se puede vincular a AC, task, decisión o hallazgo? |
| Velocidad | ¿El flujo agrega control sin bloquear cambios simples? |
| Calidad | ¿Las pruebas y evidencias detectan errores antes de cerrar? |
| Auditabilidad | ¿El snapshot permite reconstruir qué se decidió, hizo y validó? |
| Utilidad de skills | ¿`grill-me`, `grill-with-docs` y `tdd` mejoran el resultado? |

### 15.3 Criterio de éxito del piloto

La versión se considera válida si, después de probarla en al menos dos cambios reales:

- no aparecen contradicciones de estado;
- el equipo puede usar el flujo sin reinterpretarlo;
- Copilot puede seguir las fases sin saltarse artefactos;
- las evidencias son suficientes para revisar el release;
- el snapshot representa fielmente el estado cerrado;
- los skills obligatorios se usan de forma consistente cuando aplican.

---

## 16. Resumen de mitigaciones aplicadas

Esta versión corrige los gaps detectados de la versión anterior.

| Gap detectado | Mitigación aplicada |
|---|---|
| Skills agregados al final como parche | Se movieron a una sección formal antes de DoD. |
| Doble sección de REVIEW | Se eliminó el ajuste separado y se integró en `5.6 REVIEW`. |
| Redundancia entre DoD y Review | `REVIEW` ejecuta la DoD y agrega validaciones operativas; DoD queda como cierre formal. |
| Skills sin evidencia clara | Se agregó evidencia mínima por skill. |
| Skills sin trazabilidad | Se integraron a las reglas generales de trazabilidad. |
| `Regla final` no cerraba realmente el documento | Se movió al final. |
| Falta de ADRs en versión compacta | Se agregó sección de ADRs cross-feature. |
| Falta de hotfix en versión compacta | Se agregó flujo controlado de hotfix. |
| `implemented` ambiguo | Se aclaró como estado global del feature, no de artefactos. |
| `versions/vX.Y.Z/` ambiguo | Se aclaró que usa la versión global del release. |

---

## 17. Regla final

Un cambio pequeño, bien especificado, probado y cerrado con evidencia es preferible a una implementación rápida que no pueda auditarse.

Cuando exista duda, la prioridad es:

```text
entender → especificar → planificar → probar → revisar → cerrar
```

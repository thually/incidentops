# Feature Specification: Resumen de Incidentes Activos

**Feature Branch**: `002-active-incidents-summary`

**Created**: 2026-11-22

**Status**: Clarified

**Input**: User description: "Necesitamos consultar el resumen de incidentes actualmente activos (OPEN e IN_PROGRESS) tanto por API HTTP como por CLI, indicando el total activo, cuántos incumplieron su SLA y el detalle de cada incidente (título, componente, severidad, estado, minutos transcurridos y si requiere escalamiento), permitiendo filtrar opcionalmente por componente."

## Clarifications

### Session 2026-11-22

- **Interfaces acordadas**:
  - Canal HTTP: `GET /api/v1/incidents/summary` con parámetros de consulta opcionales `component` y `reference_time`.
  - Canal CLI: subcomando `summary [--component ...] [--reference-time ...]`, imprimiendo el resumen en formato JSON equivalente por salida estándar.
- **Estado vacío**: Si no existen incidentes activos o no hay coincidencias para el componente consultado, ambos canales responden con éxito (`200 OK` en HTTP / código `0` con JSON válido en CLI) retornando `total_active = 0`, `breached_count = 0` e `incidents = []`.
- **Instante de referencia**: Se admite el parámetro opcional `reference_time` (marca temporal ISO-8601) para evaluar el SLA de forma determinista; si se omite, se utiliza el instante actual.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Consulta global de incidentes activos y su estado de SLA (Priority: P1)

Como operador de soporte o responsable de operaciones, quiero consultar el resumen consolidado de todos los incidentes actualmente activos (excluyendo los ya resueltos) desde el servicio web o la terminal, para conocer de inmediato la carga operativa vigente y cuántos acuerdos de nivel de servicio (SLA) han sido incumplidos.

**Why this priority**: Es la capacidad central del Hito 002 para visibilizar incidentes en curso y detectar incumplimientos de SLA sin consultar manualmente registros resueltos.

**Independent Test**: Puede probarse de forma aislada poblando incidentes en estados activos y resueltos y consultando el resumen global sin filtros.

**Acceptance Scenarios**:

1. **Given** existen incidentes activos (`OPEN` e `IN_PROGRESS`) y al menos un incidente resuelto (`RESOLVED`) registrados en el sistema,
   **When** el operador solicita el resumen global de incidentes activos sin filtro de componente para un instante de referencia dado,
   **Then** el sistema responde con éxito incluyendo únicamente los incidentes activos (excluyendo los resueltos), indicando el conteo total activo (`total_active`), la cantidad con SLA incumplido (`breached_count`) y el detalle de cada incidente (título, componente, severidad, estado, minutos transcurridos y bandera de escalamiento).

---

### User Story 2 - Filtrado de incidentes activos por componente (Priority: P2)

Como integrante de un equipo técnico, quiero filtrar el resumen de incidentes activos por un componente específico para enfocar la atención únicamente en los fallos vigentes de mi área.

**Why this priority**: Permite reducir el ruido operativo en equipos especializados cuando existen múltiples incidentes simultáneos en distintos componentes.

**Independent Test**: Puede probarse registrando incidentes activos en al menos dos componentes distintos y verificando que la consulta filtrada retorne únicamente los del componente solicitado junto con sus conteos recalculados.

**Acceptance Scenarios**:

2. **Given** existen incidentes activos pertenecientes a distintos componentes (por ejemplo, pasarela de pagos y API de reportes),
   **When** el operador consulta el resumen filtrando por un componente específico,
   **Then** el sistema retorna únicamente los incidentes activos de ese componente, recalculando `total_active` y `breached_count` solo sobre los incidentes filtrados.

---

### User Story 3 - Manejo de estado vacío sin incidentes activos (Priority: P2)

Como operador o consumidor del tablero web, quiero recibir una respuesta estructuralmente válida y vacía cuando no existan incidentes activos o cuando ningún incidente coincida con el componente consultado, para evitar errores de interfaz.

**Why this priority**: Garantiza estabilidad operativa en momentos sin incidentes abiertos o al filtrar componentes saludables.

**Independent Test**: Puede probarse consultando el resumen sobre un repositorio sin incidentes activos o filtrando por un componente sin incidencias abiertas.

**Acceptance Scenarios**:

3. **Given** no hay incidentes activos registrados (o ninguno pertenece al componente consultado),
   **When** el operador consulta el resumen de incidentes activos (global o filtrado),
   **Then** el sistema responde con éxito (`200 OK` en web / código `0` en terminal) entregando `total_active = 0`, `breached_count = 0` y una lista vacía `incidents = []`.

---

### User Story 4 - Paridad de consulta desde la terminal (Priority: P1)

Como ingeniero de soporte en turno, quiero ejecutar la misma consulta de resumen desde la terminal con los mismos filtros opcionales y obtener la misma estructura JSON que el servicio web.

**Why this priority**: Asegura la paridad multi-interfaz exigida por la Constitución del proyecto.

**Independent Test**: Puede probarse ejecutando el subcomando `summary` con y sin `--component` / `--reference-time` y comparando el JSON emitido con el del canal HTTP.

**Acceptance Scenarios**:

4. **Given** existen incidentes activos registrados en el almacenamiento configurado,
   **When** el operador ejecuta en terminal el comando `summary` (con o sin las opciones `--component` y `--reference-time`),
   **Then** el comando finaliza con código de salida `0` e imprime un documento JSON válido con `total_active`, `breached_count` y el listado `incidents` equivalente al entregado por el canal HTTP.

---

### Edge Cases

- ¿Qué ocurre si existen únicamente incidentes en estado `RESOLVED`? Se consideran inactivos y el resumen retorna `total_active = 0`, `breached_count = 0` e `incidents = []`.
- ¿Qué ocurre cuando un incidente `P2` o `P3` fue creado fuera de horario hábil y es evaluado respecto a un `reference_time` determinista? Los minutos transcurridos y el incumplimiento de SLA se calculan respetando únicamente la ventana hábil Lunes–Viernes `08:00–18:00`.
- ¿Qué ocurre si `reference_time` se proporciona con un formato de fecha inválido? El sistema rechaza la solicitud informando error de validación (`422` en HTTP / código `1` en CLI).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema DEBE exponer la consulta de resumen de incidentes activos (`OPEN` e `IN_PROGRESS`), excluyendo incidentes en estado `RESOLVED`, tanto vía HTTP (`GET /api/v1/incidents/summary`) como vía terminal (`summary`).
- **FR-002**: El resumen DEBE incluir `total_active` (conteo total de incidentes activos que cumplen el criterio), `breached_count` (conteo de incidentes activos cuyo SLA fue incumplido) e `incidents` (lista detallada).
- **FR-003**: Cada elemento en `incidents` DEBE exponer: identificador, título, componente, severidad, estado, minutos transcurridos (`elapsed_minutes`), bandera de incumplimiento (`is_breached`) y bandera de escalamiento (`requires_escalation`).
- **FR-004**: El sistema DEBE permitir filtrar opcionalmente por `component` en ambos canales (`?component=...` en HTTP y `--component ...` en CLI).
- **FR-005**: El sistema DEBE admitir opcionalmente un `reference_time` determinista (en formato ISO-8601) en ambos canales; en ausencia de este valor, evaluará el SLA contra el instante actual.
- **FR-006**: Ante ausencia de incidentes activos o falta de coincidencias con el filtro de componente, el sistema DEBE responder exitosamente con `total_active = 0`, `breached_count = 0` e `incidents = []`.
- **FR-007**: El cálculo de minutos transcurridos, incumplimiento de SLA y requerimiento de escalamiento DEBE reutilizar exclusivamente las reglas deterministas del dominio (24/7 para `P0`/`P1`; horario hábil L–V `08:00–18:00` para `P2`/`P3`; escalamiento continuo al 75%).

### Key Entities *(include if feature involves data)*

- **Incidente Activo**: Incidente en estado `OPEN` o `IN_PROGRESS` (excluyendo `RESOLVED`), caracterizado por identificador, título, componente afectado, severidad (`P0–P3`) y fecha de creación.
- **Resumen de Incidentes Activos**: Vista agregada compuesta por `total_active`, `breached_count` y el listado de detalles de evaluación SLA por incidente activo.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100% de los 4 escenarios BDD de aceptación pasan de forma automatizada tanto para el canal HTTP como para el canal CLI.
- **SC-002**: Los resultados de `total_active`, `breached_count` y detalle por incidente son idénticos entre el canal HTTP y el canal CLI ante los mismos datos y `reference_time`.
- **SC-003**: La consulta sobre un conjunto de 10,000 incidentes con mezcla de activos y resueltos se ejecuta sin degradación N+1 y respetando el tiempo de respuesta esperado por Operaciones (< 200 ms en consulta local).

## Assumptions

- Los incidentes consultados ya se encuentran registrados en el almacenamiento configurado del sistema.
- El registro persistente de nuevos incidentes entrantes y alertas de duplicados desde la API/CLI corresponde al Hito `H003`.

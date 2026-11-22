# Feature Specification: Ciclo de Vida, Duplicados y Auditoría de SLA

**Feature Branch**: `003-incident-lifecycle-sla`

**Created**: 2026-11-22

**Status**: Clarified

**Input**: User description: "Necesitamos guardar los incidentes cuando llegan, avisar si ya había otro equivalente abierto, y consultar cómo va su SLA tanto por API como desde nuestra herramienta CLI."

## Clarifications

### Session 2026-11-22

- **Creación persistente (`POST /api/v1/incidents` y CLI `create`)**:
  - Campos obligatorios: `title` y `raw_text` (rechazando vacíos o solo espacios con `422 Unprocessable Entity` en API / código de salida `1` en CLI).
  - Campos opcionales: `incident_id` (autogenerado `INC-<HEX8>` si se omite), `created_at` (instante actual si se omite) y `status` (por defecto `"OPEN"`).
  - Respuesta exitosa `201 Created` (API) o JSON equivalente (CLI) incluyendo clasificación completa (`incident_id`, `severity`, `component`, `rationale`, `recommended_team`, `duplicate_group_key`, `consistency_ratio`), `is_duplicate` (`bool`) y `duplicate_of` (`list[str]`).
  - Criterio exacto de duplicado abierto: coincidencia por clave de agrupación de duplicados únicamente en incidentes con estado abierto (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`), excluyendo incidentes `RESOLVED` y el propio identificador recién creado.
- **Auditoría de SLA (`GET /api/v1/incidents/{incident_id}/sla` y CLI `sla`)**:
  - Parámetro opcional `reference_time` (ISO 8601) para evaluaciones deterministas (por defecto instante actual).
  - Retorna `404 Not Found` si no existe el incidente, y `422 Unprocessable Entity` si `reference_time < created_at` (código de salida `1` en CLI para ambos errores).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Registro persistente de incidentes y detección de duplicados abiertos (Priority: P1)

Como operador de soporte o sistema receptor, quiero registrar incidentes entrantes de forma persistente obteniendo su clasificación automática y un aviso inmediato si ya existe otro incidente equivalente abierto, para evitar duplicar esfuerzos de atención.

**Why this priority**: Es la base del ciclo de vida en Hito 003 para conservar incidentes y agrupar reportes repetidos en curso.

**Independent Test**: Puede probarse registrando un primer incidente y luego un segundo con el mismo síntoma subyacente, verificando la respuesta y la exclusión de incidentes ya resueltos.

**Acceptance Scenarios**:

1. **Given** no existen incidentes previos con el mismo síntoma abierto en el almacenamiento,
   **When** se registra un nuevo incidente con título y descripción válidos mediante `POST /api/v1/incidents`,
   **Then** el sistema responde `201 Created` persistiendo el incidente, asignando su identificador (`INC-<HEX8>` si no se proveyó), su clasificación completa y retornando `is_duplicate = false` y `duplicate_of = []`.

2. **Given** existe al menos un incidente abierto (`OPEN`, `IN_PROGRESS` o `ESCALATION_REQUIRED`) y opcionalmente un incidente ya resuelto (`RESOLVED`) con la misma clave de agrupación de duplicados,
   **When** se registra un nuevo incidente equivalente mediante `POST /api/v1/incidents`,
   **Then** el sistema responde `201 Created` retornando `is_duplicate = true` y listando en `duplicate_of` únicamente los identificadores de los incidentes abiertos previos (ignorando los `RESOLVED` y excluyendo el propio identificador recién creado).

---

### User Story 2 - Auditoría determinista de SLA por incidente (Priority: P1)

Como responsable de operaciones, quiero consultar el estado del acuerdo de nivel de servicio (SLA) de cualquier incidente registrado en un instante de referencia determinado, para saber si sigue dentro de ventana, si requiere escalamiento o si ya incumplió.

**Why this priority**: Permite auditar de forma determinista el cumplimiento de SLA en horario hábil (L–V `08:00–18:00` para `P2`/`P3`) y 24/7 (`P0`/`P1`).

**Independent Test**: Puede probarse registrando un incidente `P2` en viernes fuera de cierre y consultando su SLA el lunes siguiente en horario hábil.

**Acceptance Scenarios**:

3. **Given** existe un incidente de severidad `P2` registrado el viernes `2026-11-06T17:00:00`,
   **When** se consulta su SLA mediante `GET /api/v1/incidents/{incident_id}/sla` con `reference_time = 2026-11-09T09:00:00`,
   **Then** el sistema responde `200 OK` contabilizando únicamente los minutos hábiles transcurridos (`elapsed_minutes = 120`, `allowed_minutes = 480`, `remaining_minutes = 360`, `is_breached = false`, `requires_escalation = false`).

4. **Given** el almacenamiento puede o no contener un incidente registrado,
   **When** se consulta el SLA para un identificador inexistente o se envía un `reference_time` anterior a la fecha de creación del incidente,
   **Then** el sistema responde `404 Not Found` cuando el identificador no existe y `422 Unprocessable Entity` cuando `reference_time < created_at`.

---

### User Story 3 - Paridad de registro y auditoría de SLA desde terminal (Priority: P1)

Como ingeniero de soporte en turno, quiero registrar incidentes y auditar su SLA desde la terminal con resultados equivalentes al servicio web.

**Why this priority**: Garantiza la paridad multi-interfaz establecida en la Constitución.

**Independent Test**: Puede probarse ejecutando los subcomandos `create` y `sla` sobre almacenamiento aislado y validando su salida JSON y códigos de salida.

**Acceptance Scenarios**:

5. **Given** la herramienta CLI está configurada contra el almacenamiento del sistema,
   **When** el operador ejecuta `create --title ... --raw-text ...` y luego `sla --incident-id ... [--reference-time ...]`,
   **Then** ambos comandos finalizan con código `0` emitiendo por salida estándar JSON válido equivalente al del canal HTTP (incluyendo `is_duplicate`/`duplicate_of` en `create` y métricas de SLA en `sla`), y retornan código `1` ante entradas vacías, incidente inexistente o `reference_time` inválido/anterior a la creación.

---

### Edge Cases

- ¿Qué ocurre si `title` o `raw_text` se envían vacíos o solo con espacios en blanco? Ambos canales rechazan la solicitud (`422 Unprocessable Entity` en HTTP / código `1` en CLI) sin persistir registro alguno.
- ¿Qué ocurre si se omite `incident_id` al crear un incidente? El sistema genera automáticamente un identificador único con formato `INC-<HEX8>`.
- ¿Qué ocurre si se omite `created_at` o `status` al crear? Se asigna el instante actual y el estado inicial `"OPEN"`.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema DEBE permitir registrar incidentes de forma persistente mediante `POST /api/v1/incidents` (`201 Created`) y CLI `create` (código `0`), exigiendo `title` y `raw_text` no vacíos.
- **FR-002**: El sistema DEBE autogenerar `incident_id` con formato `INC-<HEX8>`, asignar `created_at` al instante actual y `status = "OPEN"` cuando estos campos opcionales se omitan.
- **FR-003**: Al registrar un incidente, el sistema DEBE clasificarlo con el motor determinista único del dominio, persistir el incidente junto con su clave de duplicados y detectar duplicados abiertos (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`) excluyendo `RESOLVED` y el propio ID recién creado, devolviendo `is_duplicate` y `duplicate_of`.
- **FR-004**: El sistema DEBE permitir consultar la evaluación determinista de SLA de un incidente mediante `GET /api/v1/incidents/{incident_id}/sla` (`200 OK`) y CLI `sla` (código `0`), aceptando `reference_time` ISO-8601 opcional.
- **FR-005**: Al consultar SLA, el sistema DEBE retornar `404 Not Found` si el incidente no existe y `422 Unprocessable Entity` si `reference_time < created_at` (código de salida `1` en CLI para ambos casos).

### Key Entities *(include if feature involves data)*

- **Incidente Persistido**: Registro con identificador único, título, componente, severidad, estado (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`), fecha de creación, fecha de resolución opcional y clave de agrupación de duplicados.
- **Evaluación de SLA**: Resultado determinista compuesto por identificador, severidad, minutos transcurridos, minutos permitidos, minutos restantes, bandera de incumplimiento y bandera de escalamiento.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100% de los 5 escenarios BDD de aceptación pasan de forma automatizada en `pytest` tanto para HTTP como para CLI sobre almacenamiento aislado.
- **SC-002**: Los resultados de clasificación, detección de duplicados abiertos y métricas de SLA son idénticos entre HTTP y CLI para entradas y `reference_time` equivalentes.

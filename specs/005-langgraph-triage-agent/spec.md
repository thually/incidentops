# Feature Specification: Triaje Agéntico con Recuperación Semántica y Respaldo Determinista

**Feature Branch**: `005-langgraph-triage-agent`

**Created**: 2026-11-28

**Status**: Clarified

**Input**: User description: "Cuando llegue un reporte de incidente (ya sea para triaje directo o para registro completo), queremos que el sistema entienda el problema real incluso si no usa palabras clave literales, consulte incidentes pasados parecidos como referencia para clasificar severidad, componente, equipo y clave de correlación de forma consistente, y garantice respaldo determinista automático ante fallos o ausencia de credenciales, exponiendo la estrategia utilizada y los incidentes similares de referencia en REST, CLI y MCP."

## Clarifications

### Session 2026-11-28

- **Campos enriquecidos de salida y retrocompatibilidad**:
  - Todo resultado de triaje (y las respuestas expuestas en HTTP REST, CLI y MCP) incorpora dos campos adicionales:
    - `strategy`: cadena de texto con valor por defecto `"heuristic"`; los valores operativos esperados son `"langgraph_agent"` (clasificación asistida por el agente inteligente) o `"heuristic_fallback"` (clasificación ejecutada por el respaldo determinista).
    - `similar_incident_ids`: colección ordenada de hasta **3** identificadores de incidentes históricos recuperados como referencia (secuencia inmutable en el dominio, serializada como lista JSON en las respuestas; lista vacía `[]` cuando no se encuentran referencias o cuando opera el respaldo determinista).
  - Retrocompatibilidad estricta: todos los contratos previos de triaje, registro de incidentes, resumen de activos, evaluación de SLA y búsqueda semántica mantienen sus campos existentes y comportamientos esperados sin romper pruebas previas.
- **Recuperación semántica como herramienta de contexto (sin playbooks ni runbooks externos)**:
  - Antes de clasificar, el agente consulta el índice semántico histórico buscando tanto incidentes abiertos como resueltos (`only_open=False`, `limit=3`, `min_similarity=0.45`) mediante un paso dedicado de recuperación (`retrieve_similar_incidents`).
  - Los incidentes recuperados sirven únicamente como referencia histórica para alinear `component`, `recommended_team` y `duplicate_group_key` con el historial real del equipo, sin depender de playbooks ni runbooks externos.
  - Si la búsqueda semántica devuelve cero resultados o falla por indisponibilidad del índice, el agente continúa clasificando el incidente con base en el texto del reporte sin abortar el flujo (`similar_incident_ids = []`).
- **Regla estricta de respaldo determinista automático**:
  - Si falta la credencial del proveedor de IA (`GEMINI_API_KEY`), si el proveedor retorna error o agota el tiempo de espera (*timeout*), o si la salida del agente contiene valores fuera de los literales permitidos de severidad (`P0`, `P1`, `P2`, `P3`) o equipo responsable (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`), el sistema invoca automáticamente el motor determinista basado en reglas y retorna un resultado válido con `strategy="heuristic_fallback"`.
- **Validación estricta de entradas**:
  - Antes de invocar al agente inteligente o al almacenamiento semántico, toda entrada con identificador (`incident_id`) o texto del reporte (`raw_text`) vacío o compuesto únicamente por espacios en blanco es rechazada de inmediato: `422 Unprocessable Entity` en HTTP REST, código de salida `1` en CLI y error controlado en MCP.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Triaje agéntico de reporte parafraseado sin palabras clave literales (Priority: P1)

Como operador de guardia, quiero que el sistema comprenda el impacto real de un reporte redactado en lenguaje natural (sin códigos HTTP literales ni palabras clave fijas) y asigne la severidad, componente, equipo responsable y clave de correlación correctos, para evitar que fallos críticos queden subclasificados.

**Why this priority**: Resuelve directamente la limitación principal del motor léxico frente a reportes parafraseados de incidentes críticos (como caídas de cobros en checkout sin mencionar `"502"`).

**Independent Test**: Puede probarse enviando un reporte parafraseado de caída total de cobros con tarjeta (sin `"502"` ni `"urgente"`) con el clasificador agéntico habilitado y verificando severidad, componente, equipo y estrategia reportada.

**Acceptance Scenarios**:

1. **Given** el clasificador agéntico está operativo y se recibe un reporte parafraseado de caída total de cobros con tarjeta en el checkout sin las palabras `"502"` ni `"urgente"`,
   **When** el operador solicita el triaje del incidente,
   **Then** el sistema clasifica el reporte con severidad `P0`, componente `payments-gateway`, equipo recomendado `Backend-Core`, clave de correlación consistente y `strategy="langgraph_agent"`.

---

### User Story 2 - Enriquecimiento del triaje con incidentes históricos similares (Priority: P1)

Como operador de incidentes, quiero que el sistema consulte incidentes pasados parecidos (tanto abiertos como resueltos) antes de decidir la clasificación y me muestre cuáles utilizó como referencia, para mantener consistencia en el nombrado de componentes, equipos y claves de correlación.

**Why this priority**: Aprovecha la memoria operativa histórica sin requerir playbooks externos y ofrece trazabilidad explicable al operador sobre por qué se eligió una clasificación.

**Independent Test**: Puede probarse precargando incidentes históricos en el índice semántico (incluyendo incidentes resueltos) y verificando que el resultado del triaje incluya hasta 3 identificadores coherentes en `similar_incident_ids`.

**Acceptance Scenarios**:

2. **Given** existen incidentes históricos similares registrados en el índice semántico (abiertos o resueltos) cuya similitud supera el umbral mínimo configurado,
   **When** el operador solicita el triaje de un nuevo reporte relacionado,
   **Then** el sistema consulta hasta 3 incidentes históricos de referencia, utiliza ese contexto para mantener coherencia en componente, equipo y clave de correlación, y expone sus identificadores en `similar_incident_ids` junto con `strategy="langgraph_agent"`.

---

### User Story 3 - Respaldo determinista automático ante fallo o ausencia de credenciales (Priority: P1)

Como responsable de confiabilidad, quiero que cualquier fallo del modelo de IA, tiempo de espera agotado, salida fuera de catálogo o ausencia de credenciales degrade de forma automática y silenciosa al motor determinista de reglas, para garantizar que el triaje nunca deje de operar.

**Why this priority**: Es una garantía operativa no negociable (resiliencia y disponibilidad sin red ni cuota de IA).

**Independent Test**: Puede probarse simulando un error del proveedor de IA, una salida con literales inválidos o la ausencia de credencial y verificando que se entrega un resultado de triaje válido con `strategy="heuristic_fallback"`.

**Acceptance Scenarios**:

3. **Given** el proveedor de IA falla, supera el tiempo de espera, retorna una severidad o equipo fuera de los valores permitidos, o no existe credencial configurada,
   **When** el operador solicita el triaje o registro de un incidente,
   **Then** el sistema degrada automáticamente al clasificador determinista por reglas sin interrumpir la operación y retorna un resultado válido con severidad y equipo dentro del catálogo permitido y `strategy="heuristic_fallback"`.

---

### User Story 4 - Rechazo temprano de entradas vacías o inválidas (Priority: P1)

Como operador del sistema, quiero que reportes con identificador o descripción vacíos o compuestos solo por espacios sean rechazados de inmediato antes de consultar el índice semántico o el modelo de IA, para evitar llamadas innecesarias y mantener la integridad de los datos.

**Why this priority**: Protege la calidad de los datos y evita consumo innecesario de cuota o latencia ante solicitudes mal formadas.

**Independent Test**: Puede probarse enviando `incident_id` o `raw_text` vacíos o con solo espacios en REST, CLI y MCP, verificando el rechazo inmediato y que el agente y el índice semántico no fueron invocados.

**Acceptance Scenarios**:

4. **Given** un reporte con `incident_id` o `raw_text` vacío o compuesto únicamente por espacios en blanco,
   **When** el operador intenta realizar el triaje desde HTTP REST, CLI o MCP,
   **Then** el sistema rechaza la solicitud antes de invocar al agente o al índice semántico, respondiendo `422` en HTTP REST, código de salida `1` en CLI y un error controlado en MCP.

---

### User Story 5 - Paridad multi-adaptador en REST, CLI y MCP (Priority: P2)

Como usuario de IncidentOps (desde web, terminal o asistente MCP), quiero que el triaje directo y el registro de incidentes utilicen exactamente el mismo flujo de clasificación y expongan de forma homogénea `strategy` y `similar_incident_ids` en los tres canales.

**Why this priority**: Mantiene la paridad funcional multi-interfaz establecida en la arquitectura del proyecto.

**Independent Test**: Puede probarse invocando `POST /api/v1/incidents/triage`, el comando CLI `triage` y las herramientas MCP `triage_incident` y `create_incident` con la misma entrada y comprobando que todos exponen `strategy` y `similar_incident_ids` con resultados consistentes.

**Acceptance Scenarios**:

5. **Given** el sistema está configurado con el flujo de triaje enriquecido,
   **When** se solicita clasificar o registrar un incidente mediante `POST /api/v1/incidents/triage`, el comando CLI `triage`, la herramienta MCP `triage_incident` y la herramienta MCP `create_incident`,
   **Then** todos los canales ejecutan el mismo caso de uso compartido y exponen en su respuesta los campos `strategy` y `similar_incident_ids` con paridad funcional y compatibilidad con todos los campos previos.

---

### Edge Cases

- **Índice semántico vacío o con error**: Si la búsqueda de incidentes similares no devuelve coincidencias o falla por indisponibilidad temporal, el agente NO aborta; continúa clasificando con el texto del reporte y retorna `similar_incident_ids = []`.
- **Exceso de candidatos similares**: Aunque existan más de 3 incidentes históricos parecidos, la referencia histórica y `similar_incident_ids` se acotan a un máximo de 3 identificadores.
- **Salida no conformante del modelo**: Si el modelo devuelve una severidad distinta de `P0`/`P1`/`P2`/`P3` o un equipo distinto de `Backend-Core`/`Platform-SRE`/`Data-DBA`/`Security-IAM`, se descarta la salida y se activa el respaldo determinista con `strategy="heuristic_fallback"`.
- **Operación sin índice semántico configurado (p. ej., modo ligero SQLite local)**: El triaje y el registro continúan operando sin errores usando el clasificador configurado (respaldo determinista por defecto), retornando `similar_incident_ids = []`.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema DEBE enriquecer el resultado de triaje con los campos `strategy` (por defecto `"heuristic"`, valores esperados `"langgraph_agent"` o `"heuristic_fallback"`) y `similar_incident_ids` (hasta 3 identificadores de incidentes históricos de referencia, serializados como lista JSON).
- **FR-002**: Antes de clasificar mediante el agente inteligente, el sistema DEBE consultar incidentes históricos similares sobre el índice semántico incluyendo incidentes abiertos y resueltos (`only_open=False`, `limit=3`, `min_similarity=0.45`) para orientar `component`, `recommended_team` y `duplicate_group_key`, sin depender de playbooks ni runbooks externos.
- **FR-003**: Si la búsqueda semántica retorna cero resultados o falla, el agente DEBE continuar la clasificación utilizando el texto del reporte y retornar `similar_incident_ids = []` sin abortar el triaje.
- **FR-004**: Ante ausencia de credencial (`GEMINI_API_KEY`), error o *timeout* del proveedor de IA, o salida fuera de los literales permitidos de severidad o equipo responsable, el sistema DEBE degradar automáticamente al clasificador determinista basado en reglas y reportar `strategy="heuristic_fallback"`.
- **FR-005**: El sistema DEBE validar `incident_id` y `raw_text` antes de invocar al agente o al índice semántico, rechazando entradas vacías o compuestas solo por espacios (`422` en REST, código `1` en CLI, error controlado en MCP).
- **FR-006**: Los canales HTTP REST (`POST /api/v1/incidents/triage`), CLI (`triage`) y MCP (`triage_incident` y `create_incident`) DEBEN compartir el mismo caso de uso de triaje y exponer de forma homogénea `strategy` y `similar_incident_ids`, manteniendo plena compatibilidad hacia atrás con los contratos previos.

### Key Entities

- **Resultado de Triaje**: Diagnóstico estructurado de un reporte de incidente compuesto por identificador, severidad (`P0–P3`), componente afectado, equipo recomendado (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`), justificación, clave normalizada de correlación (`<component>:<symptom_category>`), estrategia aplicada (`strategy`) e identificadores de incidentes históricos de referencia (`similar_incident_ids`, máximo 3).
- **Referencia Histórica Similar**: Coincidencia recuperada del historial de incidentes (abiertos o resueltos) por similitud semántica que aporta contexto de componente, equipo y síntoma al proceso de triaje.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100% de los 5 escenarios BDD definidos en esta especificación se validan de forma automatizada y determinista sin conexión a red externa ni llamadas reales a proveedores de IA.
- **SC-002**: El 100% de las pruebas existentes de hitos anteriores y de la Práctica Guiada de Semana 3 continúan pasando sin regresiones de contrato.
- **SC-003**: Ante el 100% de los fallos simulados del proveedor de IA (error, *timeout*, credenciales ausentes o salida inválida), el sistema retorna una clasificación válida dentro del catálogo de severidades y equipos con `strategy="heuristic_fallback"`.
- **SC-004**: El 100% de las entradas vacías o de solo espacios son rechazadas antes de ejecutar cualquier invocación al agente inteligente o a la búsqueda semántica.

## Assumptions

- El catálogo oficial de severidades (`P0–P3`) y equipos responsables (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`) no cambia y rige tanto al agente inteligente como al respaldo determinista.
- El historial de incidentes disponibles para consulta semántica proviene de los incidentes previamente indexados en la plataforma; no se incorporan playbooks, runbooks ni bases de conocimiento externas en este hito.
- Cuando el sistema opera en modo local ligero sin base vectorial o sin credencial de IA configurada, utiliza automáticamente el clasificador determinista preservando la disponibilidad total de todos los canales.

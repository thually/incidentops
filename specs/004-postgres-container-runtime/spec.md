# Feature Specification: Persistencia PostgreSQL y Runtime en Contenedores

**Feature Branch**: `004-postgres-container-runtime`

**Created**: 2026-11-22

**Status**: Clarified

**Input**: User description: "Necesitamos preparar el servicio para ejecutarse en contenedores junto con una base de datos relacional dedicada en producción y exponer un chequeo real de salud de conectividad."

## Clarifications

### Session 2026-11-22

- **Chequeo de salud operativo (`GET /health` y CLI `health`)**:
  - Ejecuta una verificación real de conectividad (`SELECT 1`) contra el repositorio configurado.
  - Si la conectividad es exitosa: `200 OK` en HTTP (y código `0` en CLI) con `{"status": "ok", "database": "connected"}`.
  - Si la conectividad falla (`check_health()` retorna `False`): `503 Service Unavailable` en HTTP (y código `1` en CLI) con `{"status": "error", "database": "unavailable"}`.
- **Selección dual de motor vía `DATABASE_URL`**:
  - `postgresql://...` (o `postgres://...`) selecciona el adaptador PostgreSQL sin ORM (`psycopg[binary]`).
  - `sqlite:///...` o ausencia de `DATABASE_URL` (por defecto `sqlite:///:memory:`) selecciona el adaptador SQLite para desarrollo local y pruebas rápidas sin contenedores.
- **Topología de contenedores**:
  - `Dockerfile` reproducible basado en `python:3.12-slim` usando `uv`, acompañado de `.dockerignore` limpio.
  - `docker-compose.yml` con servicio `db` (`postgres:16-alpine`, volumen persistente y `healthcheck` con `pg_isready`) y servicio `api` (`DATABASE_URL` apuntando a `db`, `depends_on` con condición `service_healthy` y `healthcheck` sobre `/health`).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Chequeo real de salud de conectividad en estado operativo (Priority: P1)

Como operador de plataforma o balanceador de carga, quiero consultar el estado de salud del servicio desde web y terminal ejecutando una comprobación real contra la base de datos configurada, para confirmar que el servicio está listo para recibir tráfico.

**Why this priority**: Es indispensable para sondas de disponibilidad (*readiness/liveness*) en contenedores y diagnóstico rápido en terminal.

**Independent Test**: Puede probarse consultando `GET /health` y ejecutando `health` en CLI contra una base operativa.

**Acceptance Scenarios**:

1. **Given** el servicio tiene conectividad operativa con la base de datos configurada (respondiendo correctamente a `SELECT 1`),
   **When** el operador consulta `GET /health` o ejecuta el comando CLI `health`,
   **Then** el sistema responde `200 OK` (código `0` en CLI) con el cuerpo JSON `{"status": "ok", "database": "connected"}`.

---

### User Story 2 - Detección explícita de indisponibilidad de base de datos (Priority: P1)

Como operador de plataforma, quiero que el chequeo de salud reporte explícitamente indisponibilidad cuando la base de datos no responde, para retirar la instancia del tráfico sin fallos silenciosos.

**Why this priority**: Evita enrutar peticiones a instancias incapaces de persistir o consultar incidentes.

**Independent Test**: Puede probarse simulando un fallo de conectividad en el repositorio (`check_health()` retornando `False`) y verificando el estado `503`.

**Acceptance Scenarios**:

2. **Given** la base de datos configurada no se encuentra accesible o falla la verificación de conectividad (`check_health()` retorna `False`),
   **When** el operador consulta `GET /health` o ejecuta el comando CLI `health`,
   **Then** el sistema responde `503 Service Unavailable` (código `1` en CLI) con el cuerpo JSON `{"status": "error", "database": "unavailable"}`.

---

### User Story 3 - Selección transparente de motor SQLite o PostgreSQL vía `DATABASE_URL` (Priority: P1)

Como desarrollador o administrador de despliegue, quiero que el servicio seleccione automáticamente el motor de persistencia según `DATABASE_URL` sin modificar la lógica de negocio ni las pruebas locales.

**Why this priority**: Permite mantener pruebas locales rápidas con SQLite y operación productiva con PostgreSQL bajo el mismo puerto secundario.

**Independent Test**: Puede probarse instanciando el repositorio desde la fábrica con `DATABASE_URL` ausente, `sqlite:///...` y `postgresql://...` (validando el tipo de adaptador seleccionado y el manejo de esquemas no soportados).

**Acceptance Scenarios**:

3. **Given** la aplicación lee la variable de entorno `DATABASE_URL`,
   **When** `DATABASE_URL` comienza con `postgresql://` se selecciona el adaptador PostgreSQL, y cuando comienza con `sqlite:///` o está ausente se selecciona SQLite (`:memory:` por defecto),
   **Then** ambos canales (HTTP y CLI) operan de forma transparente sobre el motor seleccionado manteniendo paridad de datos y formato temporal ISO-8601.

---

### User Story 4 - Orquestación reproducible en dos contenedores (`api` + `db`) (Priority: P2)

Como ingeniero de plataforma, quiero empaquetar el servicio y su base de datos PostgreSQL en una definición reproducible de contenedores, para desplegar y verificar el runtime completo de manera aislada.

**Why this priority**: Cumple el objetivo operativo de despliegue reproducible del Hito 004.

**Independent Test**: Puede probarse validando la estructura y directivas de `Dockerfile`, `.dockerignore` y `docker-compose.yml` (y ejecutando `docker compose config` si Docker está disponible).

**Acceptance Scenarios**:

4. **Given** el repositorio incluye `Dockerfile`, `.dockerignore` y `docker-compose.yml`,
   **When** se inspecciona o valida la configuración de contenedores,
   **Then** `Dockerfile` construye sobre `python:3.12-slim` con `uv`, `.dockerignore` excluye artefactos locales innecesarios (`.venv`, `.git`, `__pycache__`, `.pytest_cache`), y `docker-compose.yml` orquesta `db` (`postgres:16-alpine` con volumen persistente y `healthcheck` usando `pg_isready`) y `api` (`DATABASE_URL` hacia `db`, `depends_on` con `service_healthy` y `healthcheck` sobre `/health`).

---

### Edge Cases

- ¿Qué ocurre si `DATABASE_URL` contiene un esquema no soportado (p. ej., `mysql://...`)? La fábrica rechaza la configuración con un error explícito en lugar de degradar silenciosamente a SQLite.
- ¿Qué ocurre cuando se almacenan fechas *naive* o *aware* en PostgreSQL vs. SQLite? Ambas implementaciones almacenan marcas temporales ISO-8601 en columnas `TEXT` para garantizar paridad determinista al evaluar SLA.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: El sistema DEBE exponer `GET /health` en HTTP y el comando `health` en CLI ejecutando una comprobación real de conectividad (`SELECT 1`) mediante el caso de uso compartido y `check_health()` del puerto de repositorio.
- **FR-002**: Cuando `check_health()` es exitoso, `GET /health` DEBE retornar `200 OK` (y CLI código `0`) con `{"status": "ok", "database": "connected"}`; cuando falla, DEBE retornar `503 Service Unavailable` (y CLI código `1`) con `{"status": "error", "database": "unavailable"}`.
- **FR-003**: El adaptador PostgreSQL DEBE implementar completamente `IncidentRepositoryPort` usando `psycopg[binary]` sin ORM y almacenando marcas temporales ISO-8601 en `TEXT`.
- **FR-004**: La fábrica de repositorios DEBE seleccionar PostgreSQL ante `postgresql://...` / `postgres://...` y SQLite ante `sqlite:///...` o ausencia de `DATABASE_URL` (default `sqlite:///:memory:`).

### Non-Functional Requirements (RNF)

- **NFR-001 (Empaquetado reproducible)**: El repositorio DEBE contar con `Dockerfile` basado en `python:3.12-slim` con `uv` y `.dockerignore` limpio que excluya entornos virtuales, cachés y archivos temporales.
- **NFR-002 (Orquestación y Readiness)**: `docker-compose.yml` DEBE definir el servicio `db` (`postgres:16-alpine`, volumen persistente y `healthcheck` con `pg_isready`) y el servicio `api` (`DATABASE_URL` apuntando a `db`, `depends_on` con `condition: service_healthy` y `healthcheck` contra `/health`).
- **NFR-003 (Independencia de pruebas locales)**: La suite BDD en `pytest` DEBE ejecutarse sin requerir un demonio Docker o servidor PostgreSQL activo para validar el contrato de `/health`, `health` CLI y la selección por fábrica.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100% de los 4 escenarios BDD de `004-postgres-container-runtime` pasan de forma automatizada con `uv run pytest -v`.
- **SC-002**: `uv run ruff check src/` pasa con 0 errores respetando las fronteras hexagonales (`ADR-003` y `ADR-004`).

## Assumptions

- Los detalles de conexión productiva se inyectan mediante variables de entorno (`DATABASE_URL`, credenciales de `postgres:16-alpine` en `docker-compose.yml`).

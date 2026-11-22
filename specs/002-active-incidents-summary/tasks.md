# Tasks: Resumen de Incidentes Activos (Hito 002)

**Input**: Design documents from `/specs/002-active-incidents-summary/`
**Prerequisites**: `plan.md`, `spec.md`, `.specify/memory/constitution.md`

---

## Phase 1: Setup & Fronteras Estáticas (Ruff)

- [x] T001 Configurar `[tool.ruff.lint]` (`select = ["E4", "E7", "E9", "F", "TID"]`) y `ban-relative-imports = "parents"` en `pyproject.toml`
- [x] T002 [P] Crear `src/domain/ruff.toml` con `extend = "../../pyproject.toml"` y reglas `TID251` prohibiendo frameworks, HTTP, BD y capas externas
- [x] T003 [P] Crear `src/application/ruff.toml` con `extend = "../../pyproject.toml"` y reglas `TID251` prohibiendo frameworks web/CLI, drivers de BD y `src.adapters`
- [x] T004 [P] Crear `src/adapters/inbound/ruff.toml` con `extend = "../../../pyproject.toml"` y reglas `TID251` prohibiendo `sqlite3` y `src.adapters.outbound.sqlite_repository`

---

## Phase 2: Foundational (Puertos y Persistencia SQLite Optimizada)

- [x] T005 Definir `IncidentRepositoryPort` (`@runtime_checkable Protocol` con `save_incident`, `get_incident`, `find_open_duplicates`, `list_active_incidents`, `check_health`) en `src/application/ports.py`
- [x] T006 Implementar `SQLiteIncidentRepository` (`INNER JOIN sla_policies`, índice compuesto `(component, status)`) en `src/adapters/outbound/sqlite_repository.py` y `src/adapters/outbound/__init__.py`
- [x] T007 Implementar `get_incident_repository` leyendo `DATABASE_URL` (default `sqlite:///:memory:`) en `src/adapters/outbound/factory.py`

**Checkpoint**: `IncidentRepositoryPort` y su adaptador SQLite listos para todas las historias.

---

## Phase 3: User Story 1 & 2 & 3 — Resumen Activo, Filtro por Componente y Estado Vacío (HTTP)

- [x] T008 [US1] Agregar `get_active_incidents_summary(component_filter, reference_time)` en `src/application/services.py` delegando el SLA a `src/domain/sla_calculator.py`
- [x] T009 [P] [US1] Agregar `ActiveIncidentItem` y `ActiveIncidentsSummaryResponse` en `src/adapters/inbound/api/schemas.py`
- [x] T010 [US1] [US2] [US3] Exponer `GET /api/v1/incidents/summary` con query params opcionales `component` y `reference_time` en `src/adapters/inbound/api/app.py` (inyectando repositorio vía `src.adapters.outbound.factory`)

---

## Phase 4: User Story 4 — Paridad en CLI (Typer)

- [x] T011 [US4] Agregar subcomando `summary [--component ...] [--reference-time ...]` en `src/adapters/inbound/cli.py` emitiendo JSON equivalente por `stdout` (código `0`, o código `1` ante `reference_time` inválido)

---

## Phase 5: Pruebas de Aceptación BDD y Quality Gates

- [x] T012 [P] Crear `tests/test_spec_002_summary.py` verificando `isinstance(SQLiteIncidentRepository(), IncidentRepositoryPort)` y los 4 escenarios `test_bdd_*` (`TestClient` y `CliRunner` sobre almacenamiento aislado)
- [x] T013 Ejecutar `uv run ruff check src/` y corregir cualquier violación de fronteras o lint en `src/`
- [x] T014 Ejecutar `uv run pytest -v` verificando el 100% de las pruebas de H001 y H002 en verde

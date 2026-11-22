# Tasks: Ciclo de Vida, Duplicados y Auditoría de SLA (Hito 003)

**Input**: Design documents from `/specs/003-incident-lifecycle-sla/`
**Prerequisites**: `plan.md`, `spec.md`, `.specify/memory/constitution.md`

---

## Phase 1: Outbound & Application Core

- [x] T001 Actualizar `find_open_duplicates` en `src/adapters/outbound/sqlite_repository.py` para incluir los tres estados abiertos (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`) excluyendo `RESOLVED`
- [x] T002 Agregar `IncidentNotFoundError`, `IncidentCreationResult`, `create_incident` y `get_incident_sla` en `src/application/services.py` reutilizando `classify_incident_report`, `evaluate_sla_status` e `IncidentRepositoryPort`

---

## Phase 2: Inbound HTTP Adapter (`POST /api/v1/incidents` & `GET /api/v1/incidents/{incident_id}/sla`)

- [x] T003 [P] [US1] [US2] Agregar `CreateIncidentRequest`, `CreateIncidentResponse` y `SLAEvaluationResponse` en `src/adapters/inbound/api/schemas.py`
- [x] T004 [US1] [US2] Exponer `POST /api/v1/incidents` (`201 Created` / `422`) y `GET /api/v1/incidents/{incident_id}/sla` (`200 OK` / `404` / `422`) en `src/adapters/inbound/api/app.py` delegando en `IncidentService`

---

## Phase 3: Inbound CLI Adapter (`create` & `sla`)

- [x] T005 [US3] Agregar subcomandos `create` y `sla` en `src/adapters/inbound/cli.py` usando `src.adapters.outbound.factory.get_incident_repository` y emitiendo JSON por `stdout` (código `0`) o error por `stderr` (código `1`)

---

## Phase 4: BDD Acceptance Tests & Quality Gates

- [x] T006 [P] Crear `tests/test_spec_003_lifecycle.py` mapeando 1:1 los 5 escenarios BDD de `spec.md` (`test_bdd_*`) con `TestClient` y `CliRunner` sobre almacenamiento aislado
- [x] T007 Ejecutar `uv run ruff check src/` y verificar 0 errores de fronteras hexagonales
- [x] T008 Ejecutar `uv run pytest -v` verificando el 100% de las pruebas de H001, H002 y H003 en verde

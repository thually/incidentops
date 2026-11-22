# Tasks: Persistencia PostgreSQL y Runtime en Contenedores (Hito 004)

**Input**: Design documents from `/specs/004-postgres-container-runtime/`
**Prerequisites**: `plan.md`, `spec.md`, `.specify/memory/constitution.md`

---

## Phase 1: Outbound PostgreSQL & Factory (`ADR-004`)

- [x] T001 [US3] Implementar `PostgresIncidentRepository` cumpliendo `IncidentRepositoryPort` (`psycopg`, `dict_row`, `%s`, `INSERT ... ON CONFLICT DO UPDATE`, índices y `check_health()`) en `src/adapters/outbound/postgres_repository.py`
- [x] T002 [US3] Implementar `create_repository(database_url)` seleccionando PostgreSQL o SQLite vía `DATABASE_URL` (manteniendo alias `get_incident_repository`) en `src/adapters/outbound/factory.py`

---

## Phase 2: Application & Inbound Health Endpoints

- [x] T003 [US1] [US2] Agregar `check_health()` en `IncidentService` (`src/application/services.py`)
- [x] T004 [P] [US1] [US2] Agregar `HealthResponse` en `src/adapters/inbound/api/schemas.py`
- [x] T005 [US1] [US2] Exponer `GET /health` (`200 OK` / `503 Service Unavailable`) en `src/adapters/inbound/api/app.py`
- [x] T006 [US1] [US2] Agregar comando `health` en `src/adapters/inbound/cli.py` (código `0` / `1`)

---

## Phase 3: Container Runtime (`Dockerfile`, `.dockerignore`, `docker-compose.yml`)

- [x] T007 [P] [US4] Crear `Dockerfile` (`python:3.12-slim` + `uv`) y `.dockerignore` limpio en la raíz del proyecto
- [x] T008 [US4] Crear `docker-compose.yml` con servicios `db` (`postgres:16-alpine`, volumen persistente, `pg_isready`) y `api` (`DATABASE_URL`, `depends_on: service_healthy`, `healthcheck` sobre `/health`)

---

## Phase 4: BDD Acceptance Tests & Quality Gates

- [x] T009 [P] Crear `tests/test_spec_004_runtime_health.py` probando `/health` `200`, `/health` `503` con doble de prueba, `create_repository` (SQLite y PostgreSQL cumpliendo `IncidentRepositoryPort`), CLI `health` y estructura de archivos Docker
- [x] T010 Ejecutar `uv run ruff check src/` y `uv run pytest -v` verificando el 100% en verde

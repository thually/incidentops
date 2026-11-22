# Implementation Plan: Persistencia PostgreSQL y Runtime en Contenedores (Hito 004)

**Branch**: `004-postgres-container-runtime` | **Date**: 2026-11-22 | **Spec**: [spec.md](file:///c:/Users/alejo/OneDrive%20-%20Universidad%20Nacional%20de%20Colombia/Documentos/Semestre%202026-2/ISAIA/starter-project/specs/004-postgres-container-runtime/spec.md)

**Input**: Feature specification from `/specs/004-postgres-container-runtime/spec.md`

## Summary

Implementar `PostgresIncidentRepository` sobre `psycopg[binary]` (sin ORM, `dict_row`, SQL parametrizado `%s`, `INSERT ... ON CONFLICT DO UPDATE`, marcas temporales ISO-8601 en `TEXT` e índices equivalentes), habilitar `create_repository(database_url)` en `src/adapters/outbound/factory.py`, exponer `check_health()` en `IncidentService` con `GET /health` (`200`/`503`) y CLI `health` (`0`/`1`), y definir el runtime reproducible en `Dockerfile`, `.dockerignore` y `docker-compose.yml`.

## Technical Context

**Language/Version**: Python `>=3.10` local (`>=3.12` en contenedor) gestionado con `uv`
**Primary Dependencies**: `fastapi`, `uvicorn`, `pydantic` (v2), `typer`, `psycopg[binary]`, `sqlite3` (stdlib)
**Storage**: Dual SQLite (`sqlite3`) / PostgreSQL 16 (`psycopg[binary]`) seleccionado vía `DATABASE_URL`
**Testing**: `pytest` + `httpx` (`TestClient` y `CliRunner`), `ruff` (`TID251`/`TID252`)
**Target Platform**: Contenedores Docker (`api` + `db postgres:16-alpine`) y ejecución local
**Project Type**: Backend hexagonal multi-interfaz

## Constitution Check

- **I. Núcleo Determinista Único**: `src/domain/` permanece intacto. **PASA.**
- **II. Arquitectura Hexagonal Estricta**: `PostgresIncidentRepository` vive en `src/adapters/outbound/`; `IncidentService` depende únicamente de `IncidentRepositoryPort`; `src/adapters/inbound/` usa `src.adapters.outbound.factory`. **PASA.**
- **III. Persistencia Dual SQLite/PostgreSQL sin ORM (`ADR-004`)**: `psycopg[binary]` con SQL directo y fechas ISO-8601 en `TEXT`. **PASA.**
- **IV. BDD y Pruebas Obligatorias**: 4 escenarios BDD en `tests/test_spec_004_runtime_health.py` sin requerir Docker activo. **PASA.**
- **V. Verificación Estática Ruff**: `uv run ruff check src/` sin violaciones. **PASA.**

## Project Structure

```text
Dockerfile
.dockerignore
docker-compose.yml

src/
├── application/
│   └── services.py                  # check_health()
└── adapters/
    ├── inbound/
    │   ├── cli.py                   # comando health
    │   └── api/
    │       ├── schemas.py           # HealthResponse
    │       └── app.py               # GET /health (200 / 503)
    └── outbound/
        ├── factory.py               # create_repository(database_url)
        └── postgres_repository.py   # PostgresIncidentRepository

tests/
└── test_spec_004_runtime_health.py
```

## Complexity Tracking

Ninguna violación a la Constitución.

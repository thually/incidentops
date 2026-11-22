# Implementation Plan: Ciclo de Vida, Duplicados y Auditoría de SLA (Hito 003)

**Branch**: `003-incident-lifecycle-sla` | **Date**: 2026-11-22 | **Spec**: [spec.md](file:///c:/Users/alejo/OneDrive%20-%20Universidad%20Nacional%20de%20Colombia/Documentos/Semestre%202026-2/ISAIA/starter-project/specs/003-incident-lifecycle-sla/spec.md)

**Input**: Feature specification from `/specs/003-incident-lifecycle-sla/spec.md`

## Summary

Implementar el registro persistente de incidentes con detección de duplicados abiertos (`POST /api/v1/incidents` y CLI `create`) y la auditoría determinista de SLA (`GET /api/v1/incidents/{incident_id}/sla` y CLI `sla`), utilizando únicamente `IncidentRepositoryPort`, `IncidentService` y `src.adapters.outbound.factory` conforme a la Arquitectura Hexagonal (`ADR-003`).

## Technical Context

**Language/Version**: Python `>=3.10` gestionado con `uv`
**Primary Dependencies**: `fastapi`, `uvicorn`, `pydantic` (v2), `typer`, `sqlite3` (stdlib)
**Storage**: SQLite (`SQLiteIncidentRepository`) resuelto vía `src.adapters.outbound.factory.get_incident_repository`
**Testing**: `pytest` + `httpx` (`TestClient` y `CliRunner`), `ruff` para fronteras estáticas (`TID251`/`TID252`)
**Target Platform**: Servicio HTTP + CLI multiplataforma
**Project Type**: Backend hexagonal multi-interfaz
**Constraints**: Cero imports de `sqlite3` o repositorios concretos en `src/adapters/inbound/` ni `src/application/`; reutilización exclusiva de `src/domain/triage_rules.py` y `src/domain/sla_calculator.py`

## Constitution Check

- **I. Núcleo Determinista Único**: Clasificación vía `classify_incident_report` y SLA vía `evaluate_sla_status`. **PASA.**
- **II. Arquitectura Hexagonal Estricta**: `IncidentService` depende únicamente de `IncidentRepositoryPort`; adaptadores primarios usan `src.adapters.outbound.factory`. **PASA.**
- **III. Persistencia `sqlite3` sin ORMs**: Cumplido en `SQLiteIncidentRepository`. **PASA.**
- **IV. BDD y Pruebas Obligatorias**: 5 escenarios BDD mapeados 1:1 en `tests/test_spec_003_lifecycle.py`. **PASA.**
- **V. Verificación Estática Ruff**: `uv run ruff check src/` sin violaciones. **PASA.**

## Project Structure

```text
src/
├── application/
│   ├── ports.py          # IncidentRepositoryPort (sin cambios de firma)
│   └── services.py       # IncidentNotFoundError, create_incident, get_incident_sla
└── adapters/
    ├── inbound/
    │   ├── cli.py        # Comandos create y sla
    │   └── api/
    │       ├── schemas.py # CreateIncidentRequest/Response, SLAEvaluationResponse
    │       └── app.py     # POST /api/v1/incidents, GET /api/v1/incidents/{id}/sla
    └── outbound/
        └── sqlite_repository.py  # find_open_duplicates incluyendo ESCALATION_REQUIRED

tests/
└── test_spec_003_lifecycle.py
```

## Complexity Tracking

Ninguna violación a la Constitución.

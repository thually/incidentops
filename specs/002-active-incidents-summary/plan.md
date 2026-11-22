# Implementation Plan: Resumen de Incidentes Activos (Hito 002)

**Branch**: `002-active-incidents-summary` | **Date**: 2026-11-22 | **Spec**: [spec.md](file:///c:/Users/alejo/OneDrive%20-%20Universidad%20Nacional%20de%20Colombia/Documentos/Semestre%202026-2/ISAIA/starter-project/specs/002-active-incidents-summary/spec.md)

**Input**: Feature specification from `/specs/002-active-incidents-summary/spec.md`

## Summary

Exponer la consulta del resumen de incidentes activos (`OPEN` e `IN_PROGRESS`, excluyendo `RESOLVED`) por HTTP (`GET /api/v1/incidents/summary`) y CLI (`summary`), reutilizando el cálculo determinista de SLA (`src/domain/sla_calculator.py`), desacoplando la persistencia SQLite optimizada (`INNER JOIN sla_policies`, índice compuesto `(component, status)`) tras `IncidentRepositoryPort` (`typing.Protocol`) y `factory.py` (`DATABASE_URL`), y aplicando validación estática de fronteras hexagonales con Ruff (`TID251`/`TID252`).

## Technical Context

**Language/Version**: Python `>=3.10` gestionado con `uv`
**Primary Dependencies**: `fastapi`, `uvicorn`, `pydantic` (v2), `typer`, `sqlite3` (stdlib)
**Storage**: SQLite (`sqlite3`) configurable vía `DATABASE_URL` (default `sqlite:///:memory:`)
**Testing**: `pytest` + `httpx` (`TestClient` y `CliRunner`), `ruff` para análisis estático
**Target Platform**: Servicio local / CLI multiplataforma
**Project Type**: Backend hexagonal multi-interfaz (HTTP REST + CLI)
**Performance Goals**: Consulta sin N+1 sobre 10,000 registros (< 200 ms) usando `INNER JOIN` e índice `(component, status)`
**Constraints**: Cero imports externos en `src/domain/`; prohibido importar `sqlite3` o repositorios concretos desde `src/adapters/inbound/`
**Scale/Scope**: Hito 002 (consulta de resumen activo y preparación de `IncidentRepositoryPort` para H003/H004)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

- **I. Núcleo Determinista Único**: El cálculo de `elapsed_minutes`, `is_breached` y `requires_escalation` delega 100% en `src/domain/sla_calculator.evaluate_sla_status`. **PASA.**
- **II. Arquitectura Hexagonal Estricta (`ADR-003`)**: `ports.py` (`IncidentRepositoryPort`) y `services.py` (`IncidentService`) viven en `src/application/`; `SQLiteIncidentRepository` y `factory.py` en `src/adapters/outbound/`; los adaptadores primarios consumen únicamente `IncidentService` y `src.adapters.outbound.factory`. **PASA.**
- **III. Persistencia sin ORMs pesados**: `sqlite3` estándar con SQL parametrizado. **PASA.**
- **IV. BDD y Pruebas Obligatorias**: 4 escenarios BDD mapeados 1:1 a `test_bdd_*` en `tests/test_spec_002_summary.py`. **PASA.**
- **V. Verificación Estática con Ruff**: `pyproject.toml` + `ruff.toml` jerárquicos en `src/domain/`, `src/application/` y `src/adapters/inbound/` con `TID251` y `TID252`. **PASA.**

## Project Structure

### Documentation (this feature)

```text
specs/002-active-incidents-summary/
├── spec.md
├── plan.md
└── checklists/
    └── requirements.md
```

### Source Code (repository root)

```text
src/
├── domain/
│   ├── ruff.toml
│   ├── models.py
│   ├── triage_rules.py
│   └── sla_calculator.py
├── application/
│   ├── ruff.toml
│   ├── ports.py
│   └── services.py
└── adapters/
    ├── inbound/
    │   ├── ruff.toml
    │   ├── cli.py
    │   └── api/
    │       ├── app.py
    │       └── schemas.py
    └── outbound/
        ├── __init__.py
        ├── sqlite_repository.py
        └── factory.py

tests/
├── conftest.py
├── test_spec_001_triage.py
└── test_spec_002_summary.py
```

**Structure Decision**: Arquitectura Hexagonal en `src/{domain,application,adapters/{inbound,outbound}}/` con reglas estáticas Ruff jerárquicas por capa.

## Complexity Tracking

Ninguna violación a la Constitución detectada.

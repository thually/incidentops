# AGENTS.md — Guía Operativa del Repositorio (`incidentops-starter`)

Este archivo describe el estado actual y la forma de operar el repositorio (**IncidentOps**) tras el primer corte de Arquitectura Hexagonal (Hito 001). La Constitución técnica reside en `docs/constitution.md` y el historial de decisiones en `docs/adr/`.

---

## 1. Descripción General y Entorno

- **Proyecto**: `incidentops-starter` (`0.1.0`) — Backend en Python bajo Arquitectura Hexagonal (`ADR-003`) para triaje determinista multi-interfaz (HTTP REST y CLI), evaluación de SLA y persistencia sobre SQLite.
- **Gestor de entorno y dependencias**: [`uv`](https://docs.astral.sh/uv/) con `requires-python = ">=3.10"` (`pyproject.toml`, `uv.lock`).
- **Dependencias principales**: `fastapi`, `uvicorn`, `pydantic`, `typer`, `tiktoken`.
- **Dependencias de desarrollo**: `pytest`, `httpx`.

---

## 2. Estructura Actual del Repositorio

- `src/`
  - `src/__init__.py`: Inicialización del paquete.
  - `src/domain/`: Núcleo de dominio puro (cero dependencias de frameworks o BD).
    - `src/domain/models.py`: Entidades de dominio y tipos literales (`SeverityLevel`, `IncidentStatus`, `TeamName`, `SLARule`, `Incident`, `SLAEvaluation`, `TriageResult`).
    - `src/domain/triage_rules.py`: Motor determinista de triaje, enrutamiento por equipo y clave de duplicados (`classify_incident_report`).
    - `src/domain/sla_calculator.py`: Tabla `SLA_POLICY_TABLE` y cálculo determinista de SLA (`evaluate_sla_status`, `get_sla_rule_for_severity`) con soporte 24/7 (`P0`/`P1`) y horario hábil L–V `08:00–18:00` (`P2`/`P3`).
  - `src/application/`: Casos de uso compartidos y puertos.
    - `src/application/services.py`: `IncidentService` (`triage_incident`) y `ValidationError`.
  - `src/adapters/inbound/`: Adaptadores primarios (canales de entrada).
    - `src/adapters/inbound/api/schemas.py`: Esquemas Pydantic v2 (`TriageRequest`, `TriageResponse`).
    - `src/adapters/inbound/api/app.py`: Factoría `create_app()` y aplicación FastAPI (`POST /api/v1/incidents/triage`).
    - `src/adapters/inbound/cli.py`: Aplicación Typer con el subcomando `triage`.
  - `src/incident_repository.py`: Repositorio SQLite heredado (`IncidentRepository`, `get_active_incidents_summary`).
  - `src/context_audit.py`: Herramienta de auditoría de consumo de tokens con `tiktoken` y comparación de formatos.
- `tests/`: Suite de pruebas de aceptación BDD con `pytest` (`conftest.py`, `test_spec_001_triage.py`).
- `specs/`: Especificaciones funcionales BDD (`001-triage-endpoint-manual.md`).
- `data/`: Conjunto de incidentes de ejemplo (`sample_incidents.json`).
- `docs/`: `ROADMAP.md`, `constitution.md` y registros en `docs/adr/` (`000-template.md`, `002-calculo-sla-horario-habil.md`, `003-arquitectura-hexagonal.md`).

---

## 3. Comandos Operativos (`uv`)

Ejecutar siempre desde la raíz del proyecto:

```bash
# Sincronizar entorno virtual y dependencias declaradas en pyproject.toml
uv sync

# Ejecutar suite completa de pruebas automatizadas (BDD y aceptación)
uv run pytest

# Ejecutar el adaptador CLI de triaje
uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 --raw-text "El gateway de pagos devuelve HTTP 502"

# Levantar el servidor HTTP FastAPI
uv run uvicorn src.adapters.inbound.api.app:app --reload

# Verificación directa de módulos de dominio y repositorio
uv run python -m src.domain.triage_rules
uv run python -m src.domain.sla_calculator
uv run python -m src.incident_repository

# Auditoría de tokens y comparación de formatos de serialización
uv run python -m src.context_audit --symbol evaluate_sla_status
uv run python -m src.context_audit --compare-formats
```

---

## 4. Convenciones de Trabajo para Agentes

- **Alternar Plan / Build**: Antes de realizar cambios en el código o documentación estructural, analizar el estado actual y proponer un plan claro; pasar a la fase de construcción (`Build`) únicamente para ejecutar el plan acordado.
- **Fidelidad al estado real**: Documentar y operar únicamente sobre los módulos, comandos y dependencias que existen en el repositorio actual, respetando `docs/constitution.md` y las decisiones registradas en `docs/adr/`.

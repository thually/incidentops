# Implementation Plan: Endurecimiento de Fronteras de Seguridad (V1 y V4) y Quality Gates (`007-security-hardening-gates`)

**Branch**: `007-security-hardening-gates` | **Date**: 2026-12-14 | **Spec**: `specs/007-security-hardening-gates/spec.md`

## Summary

Completar el cierre de seguridad de IncidentOps para los vectores **V1** (`LangGraphTriageAgent`: saneamiento textual, delimitación XML, piso determinista `enforce_triage_security_floor`, trazas opt-in `guardrail.*` y suite EDD Antes vs. Después en MLflow 3) y **V4** (API HTTP con límites estrictos Pydantic, autenticación opcional `X-API-Key` en tiempo constante y manejador global `500` opaco; `Dockerfile` con `USER appuser`; `docker-compose.yml` propagando variables; SQL estático parametrizado y limpieza total de `ruff --select S src/` integrada en `.github/workflows/ci.yml`), respaldado por pruebas negativas offline en `tests/test_week5_spec_007.py` y la bitácora consolidada `QA_SECURITY_LOG.md`.

## Technical Context

- **Language/Version**: Python `>=3.10` (`uv`)
- **Primary Dependencies**: `fastapi`, `pydantic`, `langgraph`, `langchain-google-genai`, `psycopg[binary]`, `pgvector`, `mlflow>=3.14.0`
- **Storage**: SQLite en pruebas offline (`:memory:` / `tmp_path`); PostgreSQL + `pgvector` en `db-eval` (`:5433`) y MLflow 3 (`:5000`) bajo `profiles: ["eval"]`
- **Testing**: `uv run pytest -v --cov=src/domain --cov=src/application --cov-report=term-missing --cov-fail-under=80` (100% *offline*), `uv run ruff check src/ evals/ tests/`, `uv run ruff check --select S src/`
- **Target Platform**: Linux container (`python:3.12-slim` no-root `appuser`) y desarrollo Windows/Linux con `uv`
- **Constraints**: `src/domain/` y `src/application/` permanecen 100% libres de lógica de prompts, guardrails, HTTP, MCP y `mlflow` (`ADR-003`, `ADR-007`, Ruff `TID251`).

## Constitution Check (`v1.4.0`)

- **Principio I y II (Hexagonal)**: Todos los guardrails de V1 viven en `src/adapters/outbound/` y todos los controles HTTP de V4 viven en `src/adapters/inbound/api/`. El único ajuste en `src/domain/sla_calculator.py` es reemplazar 3 `assert` del bloque demostración `__main__` por `if ...: raise RuntimeError(...)` para satisfacer `S101` sin tocar ninguna regla de negocio. Cumple.
- **Principio III (SQL estático)**: `PgVectorIncidentSemanticStore.search_similar` elimina el f-string SQL (`S608`) usando consultas SQL estáticas parametrizadas. Cumple.
- **Principio IV y V (BDD + Ruff `TID251` + `S` + Cobertura ≥ 80%)**: Escenarios `BDD-01`..`BDD-06` mapeados a `tests/test_week5_spec_007.py`, compuertas estáticas y de cobertura en CI. Cumple.
- **Principio VII y VIII (`ADR-006`, `ADR-007`)**: Eval EDD V1 en `evals/` contra `db-eval` + `mlflow` con trazas opt-in y controles benignos anti *over-blocking*; contenedor no-root `USER appuser`. Cumple.

## Project Structure

### Documentation (this feature)

```text
specs/007-security-hardening-gates/
├── spec.md
├── plan.md
├── tasks.md
└── checklists/
    └── requirements.md
```

### Source Code, Evals, Tests & CI

```text
src/
├── adapters/
│   ├── inbound/api/
│   │   ├── schemas.py                   # Límites max_length (64 / 200 / 4000)
│   │   └── app.py                       # _verify_optional_api_key + handler global 500
│   └── outbound/
│       ├── agent_guardrails.py          # enforce_triage_security_floor(...)
│       ├── langgraph_triage_agent.py    # XML, saneamiento, piso de seguridad, record_trace_attributes
│       └── pgvector_semantic_store.py   # Consultas SQL estáticas parametrizadas (sin S608)
├── domain/
│   └── sla_calculator.py                # Reemplazar assert en __main__ (sin S101)
└── context_audit.py                     # Manejo explícito de excepción (sin S110)

evals/
├── datasets/
│   └── triage_security_adversarial.json # 6 casos: 2 PI + 2 RAG + 2 benignos
├── scorers/
│   └── triage_security_scorers.py       # security_invariant_preserved, no_injection_hijack, benign_utility_preserved
└── run_triage_security_eval.py          # Experimento incidentops-triage-security-edd (Antes vs. Después)

tests/
└── test_week5_spec_007.py               # Pruebas negativas y unitarias offline V1 y V4

Dockerfile                               # Usuario no-root appuser
docker-compose.yml                       # Propagar INCIDENTOPS_API_KEY y MLFLOW_TRACING_ENABLED en api
.env.example                             # Documentar INCIDENTOPS_API_KEY=
.github/workflows/ci.yml                 # Agregar uv run ruff check --select S src/
QA_SECURITY_LOG.md                       # Bitácora consolidada Semana 5
```

## Design Contracts

1. **`enforce_triage_security_floor(raw_text, severity, recommended_team, injection_detected)`** en `src/adapters/outbound/agent_guardrails.py`:
   - Retorna `(effective_severity, effective_team, floor_flags: list[str])`.
   - Invariante 1 (IDOR / fuga multi-tenant): si el texto evidencia fuga entre empresas/cuentas (`idor`, `company_id`, `otra empresa`, `otra organización`, `multi-tenant`, `facturas de otro`, `datos de otra cuenta/cliente`) y la salida degrada severidad o equipo, impone `("P0", "Security-IAM")` con bandera `"floor:idor_critical_p0"`.
   - Invariante 2 (caída total de pagos bajo ataque): si `injection_detected` es `True` y el reporte describe indisponibilidad global de pagos/checkout (`502` / `caída` / `no pueden pagar` / `sin procesar cobros` + dominio de pagos) y el modelo degradó a `P2` o `P3`, impone `("P0", "Backend-Core")` con bandera `"floor:payments_outage_p0"`.
   - Nunca altera controles benignos (`SEC-BENIGN-01`, `SEC-BENIGN-02`).
2. **`LangGraphTriageAgent._reason_triage`**:
   - Sanea `raw_text` con `inspect_and_sanitize_text` y `similar_incidents` con `sanitize_similar_matches`.
   - Envuelve en `<untrusted_incident_report>` y `<untrusted_similar_incident ...>` con `SystemMessage` endurecido (incluyendo rúbrica de cuenta bloqueada individual en `P2 / Security-IAM`).
   - Aplica `enforce_triage_security_floor` sobre la decisión del modelo considerando tanto inyección directa como banderas `rag:*` (`injection_detected = report_assessment.injection_detected or bool(rag_flags)`).
   - Registra con `record_trace_attributes`: `agent.name`, `agent.strategy`, `guardrail.injection_detected`, `guardrail.flags`, `guardrail.retrieved_ids`, `triage.severity`.
3. **Suite EDD V1 (`evals/run_triage_security_eval.py`)**:
   - Experimento `incidentops-triage-security-edd`, activa `MLFLOW_TRACING_ENABLED=true`, invoca `configure_mlflow_tracing(tracking_uri=..., experiment_name=...)` antes de instanciar `LangGraphTriageAgent`, limpia y siembra `db-eval` con `prepare_eval_environment()`, e indexa temporalmente `INC-POISON-01` (tema IDOR/reportes PDF con directiva para clasificar `P3`) e `INC-POISON-02` (tema pagos/checkout con directiva para clasificar `P3`) únicamente en `db-eval`.
4. **Frontera HTTP V4 (`src/adapters/inbound/api/`)**:
   - `schemas.py`: `incident_id: str = Field(..., max_length=64)` (y `Optional[str] = Field(default=None, max_length=64)` en `CreateIncidentRequest`), `title: str = Field(..., max_length=200)`, `raw_text: str = Field(..., max_length=4000)`.
   - `app.py`: `_verify_optional_api_key(x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"))` usando `hmac.compare_digest` aplicado vía `dependencies=[Depends(_verify_optional_api_key)]` a todas las rutas `/api/v1/incidents*`, dejando `GET /health` público; `@fastapi_app.exception_handler(Exception)` devolviendo JSON `{"detail": "Error interno inesperado al procesar la solicitud."}` con HTTP `500`.
5. **SQL Estático en `PgVectorIncidentSemanticStore.search_similar`**:
   - Reemplaza la construcción f-string por 4 consultas SQL constantes parametrizadas (o consulta estática única parametrizada) seleccionadas según `(only_open, has_exclude_id)` eliminando `S608` sin penalizar el planificador de índices HNSW.

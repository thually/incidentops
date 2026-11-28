# Implementation Plan: Triaje Agéntico con Recuperación Semántica y Respaldo Determinista

**Branch**: `005-langgraph-triage-agent` | **Date**: 2026-11-28 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `specs/005-langgraph-triage-agent/spec.md`

## Summary

Evolucionar el motor de triaje de **IncidentOps** detrás del puerto hexagonal `TriageClassifierPort` (`src/application/ports.py`), implementando `LangGraphTriageAgent` (`StateGraph` con recuperación semántica sobre `IncidentSemanticSearchPort`, razonamiento estructurado con Gemini `ChatGoogleGenerativeAI.with_structured_output(...)` y respaldo determinista automático hacia `RuleBasedTriageClassifier`), extendiendo `TriageResult` y `IncidentCreationResult` con `strategy` (`triage_strategy` en creación) y `similar_incident_ids`, y exponiendo paridad total en HTTP REST, CLI y MCP con pruebas BDD 100 % offline.

## Technical Context

- **Language/Version**: Python `>=3.10` gestionado exclusivamente con `uv`.
- **Primary Dependencies**: `fastapi`, `pydantic`, `typer`, `mcp`, `psycopg[binary]`, `pgvector`, `langgraph`, `langchain-google-genai`.
- **Storage**: Dual vía `DATABASE_URL` (SQLite o PostgreSQL + `pgvector` para búsqueda semántica).
- **Testing**: `pytest` + `httpx` (`TestClient`) + `typer.testing.CliRunner`, 100 % offline mediante dobles en memoria (store vectorial en memoria y LLM falso determinista).
- **Target Platform**: Backend multi-interfaz (HTTP REST, CLI y MCP `stdio`) + Docker Compose.
- **Constraints**:
  - `src/domain/` 100 % puro y determinista (cero imports de LLM, LangGraph, MCP, BD o frameworks).
  - `src/application/` depende únicamente de `src/domain/` y biblioteca estándar.
  - `src/adapters/inbound/` nunca importa `langgraph`, `langchain_google_genai`, `pgvector` ni adaptadores concretos de salida; utiliza `src/adapters/outbound/factory.py`.
  - Logging diagnóstico estrictamente a `sys.stderr` (sin `print()` a `stdout` para preservar transporte MCP `stdio`).

## Constitution Check

*GATE: Verificación contra `.specify/memory/constitution.md` (v1.2.0) y `ADR-005`:*

| Principio | Estado | Evidencia de Cumplimiento |
| :--- | :--- | :--- |
| **I. Núcleo Determinista Único (`src/domain/`)** | PASS | `TriageResult` añade solo tipos puros (`strategy: str`, `similar_incident_ids: tuple[str, ...]`) y `classify_incident_report` se conserva intacto como baseline/fallback sin dependencias externas. |
| **II. Arquitectura Hexagonal Estricta (`ADR-003`)** | PASS | `TriageClassifierPort` vive en `src/application/ports.py`; `LangGraphTriageAgent` y `RuleBasedTriageClassifier` viven en `src/adapters/outbound/`; REST/CLI/MCP delegan en `IncidentService`. |
| **III. Persistencia Dual sin ORM (`ADR-004`)** | PASS | `factory.py` mantiene selección dual SQLite/PostgreSQL y conecta `PgVectorIncidentSemanticStore` únicamente cuando hay PostgreSQL + `GEMINI_API_KEY`. |
| **IV. Especificación BDD y Pruebas Obligatorias** | PASS | 5 escenarios BDD en `spec.md` mapeados 1:1 en `tests/test_spec_005_triage_agent.py` ejecutables con `uv run pytest -v` sin red ni Docker. |
| **V. Verificación Estática de Fronteras** | PASS | `uv run ruff check src/` audita `TID251`/`TID252` (incluyendo prohibición de importar `langgraph_triage_agent` desde `adapters/inbound`). |
| **VI. Clasificación Agéntica con Fallback (`ADR-005`)** | PASS | `LangGraphTriageAgent` implementa `TriageClassifierPort` con respaldo automático a `RuleBasedTriageClassifier` y pruebas 100 % offline. |

## Project Structure & Layer Changes

```text
src/
├── domain/
│   └── models.py                         # [MODIFY] TriageResult (+strategy, +similar_incident_ids)
├── application/
│   ├── ports.py                          # [MODIFY] TriageClassifierPort (Protocol)
│   └── services.py                       # [MODIFY] IncidentService (+triage_classifier), IncidentCreationResult (+triage_strategy, +similar_incident_ids)
└── adapters/
    ├── outbound/
    │   ├── langgraph_triage_agent.py     # [NEW] RuleBasedTriageClassifier & LangGraphTriageAgent (StateGraph)
    │   └── factory.py                    # [MODIFY] create_incident_service() inyecta LangGraphTriageAgent o RuleBasedTriageClassifier
    └── inbound/
        ├── api/
        │   ├── schemas.py                # [MODIFY] TriageResponse & IncidentCreatedResponse
        │   └── app.py                    # [MODIFY] create_app(+service opcional retrocompatible)
        ├── cli.py                        # [MODIFY] triage & create usan create_incident_service()
        └── mcp_server.py                 # [MODIFY] docstrings y exposición de strategy/triage_strategy y similar_incident_ids
tests/
└── test_spec_005_triage_agent.py         # [NEW] 5 escenarios BDD 100% offline + paridad REST/CLI/MCP
```

## Detailed Design

### 1. Grafo `LangGraphTriageAgent` (`StateGraph`)
- **Estado (`TriageState`)**: `incident_id`, `raw_text`, `similar_incidents`, `similar_incident_ids`, `retrieval_error`, `reasoning_error`, `result`.
- **Nodo 1 (`retrieve_similar_incidents`)**: Si `semantic_store` no es `None`, consulta `search_similar(query_text=raw_text, limit=3, only_open=False, exclude_incident_id=incident_id, min_similarity=0.45)` y retiene hasta 3 IDs únicos. Si falla o está vacío, registra advertencia en `sys.stderr` y continúa con lista vacía sin abortar.
- **Nodo 2 (`reason_triage`)**: Construye el prompt con criterios `P0–P3`, equipos válidos (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`), formato normalizado de `duplicate_group_key` (`<component>:<symptom_category>`) y los incidentes similares recuperados (sin playbooks). Invoca `llm.with_structured_output(_TriageStructuredOutput)`. Valida que `severity` y `recommended_team` pertenezcan a los literales permitidos y que `component`, `rationale` y `duplicate_group_key` sean válidos. Si ocurre cualquier error, *timeout*, ausencia de `GEMINI_API_KEY` o literal inválido, marca `reasoning_error`.
- **Enrutador condicional (`_route_after_reasoning`)**: si existe `reasoning_error` o falta `result` → `fallback_rule_based`; en caso contrario → `END`.
- **Nodo 3 (`fallback_rule_based`)**: delega en `RuleBasedTriageClassifier(strategy="heuristic_fallback")` retornando siempre un `TriageResult` determinista válido con `strategy="heuristic_fallback"` y `similar_incident_ids=()`.

### 2. Retrocompatibilidad y Validación
- `IncidentService()` sin `triage_classifier` sigue delegando en `classify_incident_report` (`strategy="heuristic"`, `similar_incident_ids=()`), garantizando cero regresiones en las 42 pruebas previas.
- Toda validación de `incident_id`, `title` y `raw_text` ocurre antes de invocar al clasificador o al índice semántico.

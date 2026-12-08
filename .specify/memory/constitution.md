<!--
Sync Impact Report:
- Version change: 1.2.0 -> 1.3.0 (MINOR: incorpora ADR-006 — evaluación sistemática y aislada de agentes con MLflow 3 autohospedado en evals/, bloqueo estático TID251 de mlflow, combinación de scorers deterministas + LLM-as-a-Judge parametrizado, pruebas 100% offline y calibración humana)
- Modified principles:
  - V. Verificación Estática de Fronteras Hexagonales (amplía el alcance de Ruff a `src/ evals/ tests/` incluyendo el bloqueo `TID251` de `mlflow`)
- Added principles:
  - VII. Evaluación Sistemática y Aislada de Agentes (`ADR-006`)
- Added sections: None
- Removed sections: None
- Modified sections:
  - Stack Técnico y Restricciones (incorpora plataforma de evaluación MLflow 3 autohospedado y `db-eval` bajo `profiles: ["eval"]`)
  - Flujo de Desarrollo y Quality Gates (actualiza comando de Ruff a `uv run ruff check src/ evals/ tests/`)
- Follow-up TODOs: None
-->

# IncidentOps Constitution

## Core Principles

### I. Núcleo Determinista Único (`src/domain/`)

Toda la lógica de negocio determinista y las invariantes del sistema DEBEN residir exclusivamente en `src/domain/` (`models.py`, `triage_rules.py`, `sla_calculator.py`) y NUNCA deben duplicarse en adaptadores de entrada, salida ni consultas SQL. El dominio DEBE permanecer 100% puro y determinista —preservando `classify_incident_report` como línea base y mecanismo de fallback— y estrictamente libre de frameworks web, CLI, motores de base de datos, SDKs de LLM (`langchain`, `langchain-google-genai`), `langgraph`, `mcp` o `mlflow`. El dominio rige de forma determinista las severidades `P0–P3` (`P0` 60 min 24/7, `P1` 240 min 24/7, `P2` 480 min en horario hábil L–V `08:00–18:00`, `P3` 1440 min en horario hábil L–V `08:00–18:00`), el escalamiento preventivo y continuo al 75% (`ADR-002`), los equipos válidos (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`), los estados válidos (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`) y la clave normalizada de duplicados (`<component>:<symptom_category>`).

### II. Arquitectura Hexagonal Estricta (`ADR-003`)

El código DEBE respetar la inversión de dependencias hacia el centro:
- `src/domain/` DEBE permanecer libre de imports externos de frameworks web, CLI, MCP, motores de base de datos, SDKs de LLM, librerías de orquestación agéntica o plataformas de evaluación (`mlflow`).
- `src/application/` DEBE centralizar los puertos secundarios (`ports.py` mediante `typing.Protocol`) y los casos de uso compartidos (`services.py` con `IncidentService`), dependiendo únicamente de `src/domain/`.
- `src/adapters/inbound/` DEBE exponer `IncidentService` con paridad funcional mediante FastAPI (REST), Typer (CLI) y servidor MCP (`mcp_server.py`), sin duplicar lógica de negocio.
- `src/adapters/outbound/` DEBE implementar los puertos secundarios de persistencia, búsqueda semántica y clasificación/detección agéntica de forma intercambiable y configurable mediante la fábrica de dependencias (`factory.py`).

### III. Persistencia Dual SQLite/PostgreSQL sin ORM (`ADR-004`)

La persistencia DEBE operar sin ORMs pesados bajo selección dual controlada exclusivamente por `DATABASE_URL` en `src/adapters/outbound/factory.py`:
- **SQLite (`sqlite3` estándar)**: Para desarrollo local y pruebas de aceptación aisladas (`sqlite:///:memory:` o archivo).
- **PostgreSQL (`psycopg[binary]` + `pgvector`)**: Para entornos dedicados en contenedores (`postgresql://...` contra `pgvector/pgvector:pg16`), almacenando marcas temporales ISO 8601 en columnas `TEXT` para garantizar paridad temporal exacta entre motores y embeddings vectoriales cuando el almacenamiento semántico esté habilitado.
Cualquier cambio futuro de motor o incorporación de ORM requiere un ADR previo aceptado en `docs/adr/`.

### IV. Especificación BDD y Pruebas de Aceptación Obligatorias

Toda nueva funcionalidad DEBE partir de una especificación funcional en formato BDD (`Given / When / Then`) y contar con pruebas de aceptación automatizadas ejecutables con `uv run pytest -v`. Ningún hito o cambio se considera completo si la suite de `pytest` falla o si las pruebas requieren infraestructura externa o acceso a red para validar la lógica de dominio, aplicación y adaptadores.

### V. Verificación Estática de Fronteras Hexagonales

La integridad de las fronteras arquitectónicas y la calidad del código DEBEN auditarse de forma estática mediante Ruff ejecutando `uv run ruff check src/ evals/ tests/`. Cualquier violación de límites de importación entre capas (`domain`, `application`, `adapters`), incluido el bloqueo `TID251` de `mlflow` en `src/domain/`, `src/application/` y `src/adapters/inbound/`, bloquea la aceptación del cambio.

### VI. Clasificación Agéntica Desacoplada con Respaldo Determinista (`ADR-005`)

Todo clasificador o agente basado en IA (incluido `LangGraphTriageAgent`) DEBE residir exclusivamente en `src/adapters/outbound/` implementando `TriageClassifierPort` (definido en `src/application/ports.py`), sin filtrar dependencias de LLM ni LangGraph hacia `src/domain/` ni `src/application/`. Todo clasificador con IA DEBE garantizar un respaldo determinista automático hacia `RuleBasedTriageClassifier` (respaldado por `classify_incident_report` en `src/domain/triage_rules.py`) ante errores de red, tiempos agotados, cuotas agotadas o ausencia de credenciales (`GEMINI_API_KEY`). Asimismo, todo comportamiento agéntico DEBE verificarse mediante pruebas automatizadas 100% offline usando dobles de prueba (almacenamiento semántico en memoria y LLM falso determinista).

### VII. Evaluación Sistemática y Aislada de Agentes (`ADR-006`)

Todo código de evaluación (datasets dorados, *scorers*, jueces LLM, ejecutores e inspectores) DEBE residir fuera del núcleo de negocio en `evals/`, manteniendo `mlflow` estrictamente prohibido por Ruff (`TID251`) en `src/domain/`, `src/application/` y `src/adapters/inbound/`. Toda ejecución en vivo de evaluaciones DEBE operar contra contenedores dedicados bajo `profiles: ["eval"]` (`db-eval` + `mlflow`) sin leer ni alterar la base de datos operativa (`db`). Asimismo, toda suite de evaluación de agentes DEBE combinar *scorers* deterministas sobre contratos estructurados con un juez *LLM-as-a-Judge* parametrizado mediante `GEMINI_JUDGE_MODEL`, y DEBE contar con pruebas unitarias 100% *offline* en `tests/` más auditoría periódica de calibración contra juicio humano.

## Stack Técnico y Restricciones

- **Lenguaje y gestor de dependencias**: Python `>=3.10` gestionado exclusivamente con `uv` (`pyproject.toml`, `uv.lock`).
- **Adaptadores de entrada**: `FastAPI` + `Pydantic v2` para HTTP REST, `Typer` para CLI y `mcp` (SDK oficial v2, transporte `stdio` con logging exclusivo a `stderr`) para MCP.
- **Adaptadores de salida**: Persistencia dual sin ORM mediante `sqlite3` estándar y `psycopg[binary]` para PostgreSQL, búsqueda vectorial con `pgvector`, y agentes/clasificadores IA con `langgraph` y `langchain-google-genai` (Gemini) confinados estrictamente a `src/adapters/outbound/`.
- **Runtime en contenedores**: Topología multi-contenedor Docker Compose (`api` + `db` `pgvector/pgvector:pg16`) conforme a `ADR-004`, y perfil aislado `profiles: ["eval"]` (`db-eval` + `mlflow` `ghcr.io/mlflow/mlflow:v3.18.0`) conforme a `ADR-006`.
- **Evaluación de agentes**: `mlflow>=3.14.0` (`mlflow.genai.evaluate()`, `@scorer`, `make_judge`) confinado exclusivamente a `evals/` y validado con pruebas *offline* en `tests/`.
- **Calidad y verificación**: `pytest` (+ `httpx` para `TestClient`) y `ruff` para análisis estático.

## Flujo de Desarrollo y Quality Gates

1. **Especificación antes que código**: Toda iteración sigue el flujo `constitution` → `specify` → `clarify` → `plan` → `tasks` → `analyze` → `implement`.
2. **Quality Gates obligatorios antes de dar por cerrada una tarea**:
   - `uv run ruff check src/ evals/ tests/` sin errores.
   - `uv run pytest -v` con el 100% de las pruebas de aceptación y offline en verde.
   - Trazabilidad verificada entre los escenarios BDD de `specs/` y los casos de prueba en `tests/`.

## Governance

Esta Constitución prevalece sobre cualquier práctica ad-hoc del repositorio y complementa la guía operativa de `AGENTS.md`. Toda enmienda a estos principios requiere documentar la justificación, actualizar la versión semántica según el impacto (`MAJOR` para cambios incompatibles o eliminación de principios, `MINOR` para nuevos principios o ampliaciones materiales, `PATCH` para aclaraciones) y verificar la consistencia con `docs/adr/`.

**Version**: 1.3.0 | **Ratified**: 2026-11-22 | **Last Amended**: 2026-12-08

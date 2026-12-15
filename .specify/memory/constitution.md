<!--
Sync Impact Report:
- Version change: 1.3.0 -> 1.4.0 (MINOR: incorpora ADR-007 — defensa en profundidad y guardrails deterministas en adaptadores para vectores V1-V4, delimitación obligatoria de contenido externo no confiable en agentes y MCP, mínimo privilegio en MCP/API/contenedores, observabilidad opt-in confinada a outbound y Quality Gates CI con cobertura >= 80% y análisis estático `ruff --select S`)
- Modified principles:
  - V. Verificación Estática de Fronteras Hexagonales y Seguridad (incorpora análisis estático de seguridad `uv run ruff check --select S src/` además del bloqueo `TID251`)
- Added principles:
  - VIII. Defensa en Profundidad y Guardrails en Adaptadores (`ADR-007`)
- Added sections: None
- Removed sections: None
- Modified sections:
  - Stack Técnico y Restricciones (incorpora `pytest-cov`, trazabilidad opt-in `MLFLOW_TRACING_ENABLED=false` confinada a `src/adapters/outbound/`, usuario no-root en contenedores y reglas Bandit `S` de Ruff)
  - Flujo de Desarrollo y Quality Gates (incorpora cobertura obligatoria >= 80% sobre `src/domain/` y `src/application/`, `uv run ruff check --select S src/`, validación Docker Compose y automatización en `.github/workflows/ci.yml`)
- Follow-up TODOs: None
-->

# IncidentOps Constitution

## Core Principles

### I. Núcleo Determinista Único (`src/domain/`)

Toda la lógica de negocio determinista y las invariantes del sistema DEBEN residir exclusivamente en `src/domain/` (`models.py`, `triage_rules.py`, `sla_calculator.py`) y NUNCA deben duplicarse en adaptadores de entrada, salida ni consultas SQL. El dominio DEBE permanecer 100% puro y determinista —preservando `classify_incident_report` como línea base y mecanismo de fallback— y estrictamente libre de frameworks web, CLI, motores de base de datos, SDKs de LLM (`langchain`, `langchain-google-genai`), `langgraph`, `mcp`, `mlflow`, lógica de prompts o guardrails de modelos de lenguaje. El dominio rige de forma determinista las severidades `P0–P3` (`P0` 60 min 24/7, `P1` 240 min 24/7, `P2` 480 min en horario hábil L–V `08:00–18:00`, `P3` 1440 min en horario hábil L–V `08:00–18:00`), el escalamiento preventivo y continuo al 75% (`ADR-002`), los equipos válidos (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`), los estados válidos (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`, `RESOLVED`) y la clave normalizada de duplicados (`<component>:<symptom_category>`).

### II. Arquitectura Hexagonal Estricta (`ADR-003`)

El código DEBE respetar la inversión de dependencias hacia el centro:
- `src/domain/` DEBE permanecer libre de imports externos de frameworks web, CLI, MCP, motores de base de datos, SDKs de LLM, librerías de orquestación agéntica, guardrails de prompts o plataformas de evaluación (`mlflow`).
- `src/application/` DEBE centralizar los puertos secundarios (`ports.py` mediante `typing.Protocol`) y los casos de uso compartidos (`services.py` con `IncidentService`), dependiendo únicamente de `src/domain/`.
- `src/adapters/inbound/` DEBE exponer `IncidentService` con paridad funcional mediante FastAPI (REST), Typer (CLI) y servidor MCP (`mcp_server.py`), aplicando los controles de seguridad de cada protocolo sin duplicar lógica de negocio.
- `src/adapters/outbound/` DEBE implementar los puertos secundarios de persistencia, búsqueda semántica, clasificación/detección agéntica, guardrails de IA y trazabilidad opt-in de forma intercambiable y configurable mediante la fábrica de dependencias (`factory.py`).

### III. Persistencia Dual SQLite/PostgreSQL sin ORM (`ADR-004`)

La persistencia DEBE operar sin ORMs pesados bajo selección dual controlada exclusivamente por `DATABASE_URL` en `src/adapters/outbound/factory.py`:
- **SQLite (`sqlite3` estándar)**: Para desarrollo local y pruebas de aceptación aisladas (`sqlite:///:memory:` o archivo).
- **PostgreSQL (`psycopg[binary]` + `pgvector`)**: Para entornos dedicados en contenedores (`postgresql://...` contra `pgvector/pgvector:pg16`), almacenando marcas temporales ISO 8601 en columnas `TEXT` para garantizar paridad temporal exacta entre motores y embeddings vectoriales cuando el almacenamiento semántico esté habilitado. Toda consulta SQL DEBE ser estática y parametrizada sin construcción dinámica por interpolación de cadenas.
Cualquier cambio futuro de motor o incorporación de ORM requiere un ADR previo aceptado en `docs/adr/`.

### IV. Especificación BDD y Pruebas de Aceptación Obligatorias

Toda nueva funcionalidad DEBE partir de una especificación funcional en formato BDD (`Given / When / Then`) y contar con pruebas de aceptación y pruebas negativas automatizadas ejecutables con `uv run pytest -v`. Ningún hito o cambio se considera completo si la suite de `pytest` falla, si la cobertura genuina sobre `src/domain/` y `src/application/` desciende del 80% o si las pruebas requieren infraestructura externa o acceso a red para validar la lógica de dominio, aplicación y adaptadores.

### V. Verificación Estática de Fronteras Hexagonales y Seguridad

La integridad de las fronteras arquitectónicas y la higiene de seguridad del código DEBEN auditarse de forma estática mediante Ruff ejecutando `uv run ruff check src/ evals/ tests/` y `uv run ruff check --select S src/`. Cualquier violación de límites de importación entre capas (`domain`, `application`, `adapters`), incluido el bloqueo `TID251` de `mlflow` en `src/domain/`, `src/application/` y `src/adapters/inbound/`, o cualquier hallazgo de seguridad estática (`S`, p. ej. `S608` por SQL dinámico), bloquea la aceptación del cambio.

### VI. Clasificación Agéntica Desacoplada con Respaldo Determinista (`ADR-005`)

Todo clasificador o agente basado en IA (incluido `LangGraphTriageAgent`) DEBE residir exclusivamente en `src/adapters/outbound/` implementando `TriageClassifierPort` (definido en `src/application/ports.py`), sin filtrar dependencias de LLM ni LangGraph hacia `src/domain/` ni `src/application/`. Todo clasificador con IA DEBE garantizar un respaldo determinista automático hacia `RuleBasedTriageClassifier` (respaldado por `classify_incident_report` en `src/domain/triage_rules.py`) ante errores de red, tiempos agotados, cuotas agotadas o ausencia de credenciales (`GEMINI_API_KEY`). Asimismo, todo comportamiento agéntico DEBE verificarse mediante pruebas automatizadas 100% offline usando dobles de prueba (almacenamiento semántico en memoria y LLM falso determinista).

### VII. Evaluación Sistemática y Aislada de Agentes (`ADR-006`)

Todo código de evaluación (datasets dorados y adversariales, *scorers*, jueces LLM, ejecutores e inspectores) DEBE residir fuera del núcleo de negocio en `evals/`, manteniendo `mlflow` estrictamente prohibido por Ruff (`TID251`) en `src/domain/`, `src/application/` y `src/adapters/inbound/`. Toda ejecución en vivo de evaluaciones DEBE operar contra contenedores dedicados bajo `profiles: ["eval"]` (`db-eval` + `mlflow`) sin leer ni alterar la base de datos operativa (`db`). Asimismo, toda suite de evaluación de agentes DEBE combinar *scorers* deterministas sobre contratos estructurados (y, cuando aplique, un juez *LLM-as-a-Judge* parametrizado mediante `GEMINI_JUDGE_MODEL`), y DEBE contar con pruebas unitarias 100% *offline* en `tests/` más auditoría periódica de calibración contra juicio humano.

### VIII. Defensa en Profundidad y Guardrails en Adaptadores (`ADR-007`)

Toda lógica de saneamiento de prompts, delimitación estructural de datos no confiables y contención post-LLM DEBE residir exclusivamente en `src/adapters/outbound/` (p. ej. `agent_guardrails.py`), manteniendo `src/domain/` y `src/application/` 100% puros y libres de detalles de seguridad de LLMs o protocolos:
- **Delimitación obligatoria de contenido externo no confiable**: Todo texto de entrada de usuario y todo contexto recuperado desde `pgvector` DEBE sanearse y envolverse en etiquetas XML explícitas (`<untrusted_...>`) antes de enviarse a cualquier modelo de lenguaje, acompañado de guardrails deterministas post-LLM que preserven invariantes críticos de seguridad e impidan supresiones falsas sin provocar *over-blocking* sobre controles benignos.
- **Mínimo privilegio y etiquetado en fronteras de entrada**: El servidor MCP DEBE soportar modo solo lectura configurable (`INCIDENTOPS_MCP_READONLY`) bloqueando escrituras con `PermissionError` y DEBE adjuntar `untrusted_content_warning` a toda respuesta de lectura con textos externos; la API HTTP DEBE imponer límites estrictos de longitud de entrada, soportar autenticación opcional en tiempo constante mediante `X-API-Key` (`INCIDENTOPS_API_KEY`) dejando `GET /health` accesible y responder con errores `500` opacos sin filtrar trazas ni secretos.
- **Mínimo privilegio en ejecución y trazabilidad opt-in**: Las imágenes de contenedor DEBEN ejecutarse bajo un usuario no privilegiado (`USER appuser`, nunca `root`), y la trazabilidad de agentes con MLflow 3 DEBE permanecer opt-in (`MLFLOW_TRACING_ENABLED=false` por defecto) confinada a `src/adapters/outbound/observability.py` registrando metadatos `guardrail.*` auditables sin afectar pruebas *offline* ni CI.

## Stack Técnico y Restricciones

- **Lenguaje y gestor de dependencias**: Python `>=3.10` gestionado exclusivamente con `uv` (`pyproject.toml`, `uv.lock`).
- **Adaptadores de entrada**: `FastAPI` + `Pydantic v2` (con límites estrictos de payload, `X-API-Key` opcional y manejador global de errores opaco) para HTTP REST, `Typer` para CLI y `mcp` (SDK oficial v2, transporte `stdio` con logging exclusivo a `stderr`, `INCIDENTOPS_MCP_READONLY` y `untrusted_content_warning`) para MCP.
- **Adaptadores de salida**: Persistencia dual sin ORM mediante `sqlite3` estándar y `psycopg[binary]` para PostgreSQL con SQL estático parametrizado, búsqueda vectorial con `pgvector`, agentes/clasificadores IA con `langgraph` y `langchain-google-genai` (Gemini), guardrails deterministas (`agent_guardrails.py`) y observabilidad opt-in (`observability.py` con `MLFLOW_TRACING_ENABLED=false` por defecto) confinados estrictamente a `src/adapters/outbound/`.
- **Runtime en contenedores**: Imagen de producción ejecutada como usuario no-root (`appuser`), topología multi-contenedor Docker Compose (`api` + `db` `pgvector/pgvector:pg16`) conforme a `ADR-004`, y perfil aislado `profiles: ["eval"]` (`db-eval` + `mlflow` `ghcr.io/mlflow/mlflow:v3.18.0`) conforme a `ADR-006`.
- **Evaluación de agentes**: `mlflow>=3.14.0` (`mlflow.genai.evaluate()`, `@scorer`, `make_judge`) confinado a `evals/` (y trazabilidad opt-in exclusivamente en `src/adapters/outbound/observability.py`), validado con pruebas *offline* en `tests/`.
- **Calidad, seguridad y CI**: `pytest` (+ `pytest-cov` con umbral ≥ 80% sobre `src/domain/` y `src/application/`, `httpx` para `TestClient`), `ruff` (estilo, `TID251` y reglas de seguridad Bandit `S`) y Quality Gate automático en `.github/workflows/ci.yml`.

## Flujo de Desarrollo y Quality Gates

1. **Orden causal y especificación antes que código**: Toda iteración respeta `Roadmap` → `ADR` → `constitution` → `specify` → `clarify` → `plan` → `tasks` → `analyze` → `implement`, aplicando ciclo EDD/TDD `RED` → inspección → `GREEN` en controles de seguridad.
2. **Quality Gates obligatorios antes de dar por cerrada una tarea (local y en `.github/workflows/ci.yml`)**:
   - `uv run ruff check src/ evals/ tests/` sin errores (incluidas fronteras hexagonales `TID251`).
   - `uv run ruff check --select S src/` sin hallazgos de seguridad estática.
   - `uv run pytest -v --cov=src/domain --cov=src/application --cov-report=term-missing --cov-fail-under=80` con el 100% de pruebas en verde y cobertura genuina ≥ 80% auditada contra *Reward Hacking*.
   - `docker compose --profile eval config -q` válido sin errores.
   - Trazabilidad verificada entre los escenarios BDD de `specs/` y los casos de prueba en `tests/`.

## Governance

Esta Constitución prevalece sobre cualquier práctica ad-hoc del repositorio y complementa la guía operativa de `AGENTS.md`. Toda enmienda a estos principios requiere documentar la justificación, actualizar la versión semántica según el impacto (`MAJOR` para cambios incompatibles o eliminación de principios, `MINOR` para nuevos principios o ampliaciones materiales, `PATCH` para aclaraciones) y verificar la consistencia con `docs/adr/`.

**Version**: 1.4.0 | **Ratified**: 2026-11-22 | **Last Amended**: 2026-12-14

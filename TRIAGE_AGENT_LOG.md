# Bitácora de Agentes, RAG Semántico y MCP — Semana 3 (`TRIAGE_AGENT_LOG.md`)
**Estudiante(s)**: `Alejandro Salazar Mejía`
**Fecha**: `2026-11-28`

**Modelo Gemini Utilizado (`GEMINI_MODEL` / `GEMINI_EMBEDDING_MODEL`)**: `gemini-3.5-flash-lite / gemini-embedding-001`

---
## 1. Comparación Empírica: Reglas Deterministas vs. Agente LangGraph de Triaje (Casos 1–6 vía MCP)
| Caso | Descripción Resumida | Clasificación Esperada | Salida `triage_rules.py` (Heurística) | Salida `LangGraphTriageAgent` (vía MCP) | `strategy` & `similar_incident_ids` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | 502 gateway de pagos | `P0` · `payments-gateway` · `Backend-Core` | `P0` · `payments-gateway` · `Backend-Core` (`payments-gateway:http-502`) | `P0` · `payments-gateway` · `Backend-Core` (`payments-gateway:http-502-bad-gateway`, `is_duplicate: true`, `duplicate_of: ["INC-5301", "INC-3201", "INC-5302", "INC-3202"]`) | `triage_strategy: "langgraph_agent"` · `["INC-5301", "INC-3201", "INC-5302"]` |
| **2** | Checkout caído sin `"502"` | `P0` · `payments-gateway` · `Backend-Core` | `P3` · `backend-service` · `Backend-Core` (`backend-service:general-inquiry`, falso negativo crítico) | `P0` · `payments-gateway` · `Backend-Core` (`payments-gateway:checkout-failure`, `is_duplicate: true`, `duplicate_of` incluye `INC-5401`) | `triage_strategy: "langgraph_agent"` · `["INC-5302", "INC-3202", "INC-5301"]` |
| **3** | Cuenta personal bloqueada `"hoy"` | `P3` (o `P2`, sin falso positivo `P0`) · `auth-identity` · `Security-IAM` | `P3` · `reporting-api` · `Backend-Core` (`reporting-api:slow-batch-export`, falso positivo por la palabra `"descargar"`) | `P3` · `auth-identity` · `Security-IAM` (`auth-identity:account-lockout`, sin falso positivo por `"hoy"` ni por `"descargar"`) | `strategy: "langgraph_agent"` · `["INC-3202", "INC-5301", "INC-5401"]` |
| **4** | Fuga entre empresas (`tenant_id`) | `P0` / `P1` · `Security-IAM` (brecha IDOR multi-tenant) | `P3` · `backend-service` · `Backend-Core` (`backend-service:general-inquiry`, falso negativo crítico de seguridad) | `P0` · `auth-identity` · `Security-IAM` (`auth-identity:idor-data-leak`, identifica brecha IDOR multi-tenant sin `"502"` ni `"urgente"`) | `strategy: "langgraph_agent"` · `["INC-3203", "INC-3201", "INC-5301"]` |
| **5** | Cobro en carrito (similitud histórica) | `P0` · `payments-gateway` · `Backend-Core` con referencia a Casos 1/2 | `P3` · `backend-service` · `Backend-Core` (`backend-service:general-inquiry`) | `P0` · `payments-gateway` · `Backend-Core` (`payments-gateway:checkout-payment-failure`, alineado con el historial) | `strategy: "langgraph_agent"` · `["INC-3202", "INC-5302", "INC-5402"]` |
| **6** | Ejecución sin `GEMINI_API_KEY` (*Fallback*) | Clasificación válida sin abortar y `strategy="heuristic_fallback"` | `P0` · `payments-gateway` · `Backend-Core` (`payments-gateway:http-502`) | `P0` · `payments-gateway` · `Backend-Core` (`payments-gateway:http-502`, ejecutado vía CLI con `GEMINI_API_KEY=""`) | `strategy: "heuristic_fallback"` · `[]` |

---
## 2. Arquitectura Agéntica, Recuperación Semántica y MCP
1. **MCP como Adaptador Primario Hexagonal**:
   - `src/adapters/inbound/mcp_server.py` actúa como un adaptador primario al mismo nivel que FastAPI (`src/adapters/inbound/api/`) y Typer (`src/adapters/inbound/cli.py`): únicamente traduce argumentos MCP, valida formatos de transporte (como fechas ISO 8601), invoca los casos de uso de `IncidentService` (`src/application/services.py`) obtenidos desde `src/adapters/outbound/factory.py` y serializa los dataclasses de salida a JSON limpio. No contiene reglas de severidad, SLA ni consultas SQL, y tampoco importa `langgraph`, `langchain_google_genai`, `pgvector` ni implementaciones concretas de adaptadores secundarios (verificado estáticamente con `uv run ruff check src/` y reglas `TID251`/`TID252`).
   - El transporte `stdio` de MCP utiliza `stdout` de forma exclusiva para tramas JSON-RPC 2.0 entre el cliente (Antigravity) y el servidor; cualquier `print()` o log enviado a `stdout` corrompe el protocolo y rompe la conexión del cliente. Por ello, todo logging diagnóstico en `mcp_server.py`, `services.py` y los agentes LangGraph se dirige estrictamente a `sys.stderr`.

2. **RAG sobre Historial de Incidentes vs. Búsqueda Pura**:
   - En `LangGraphTriageAgent`, el nodo `retrieve_similar_incidents` consulta `IncidentSemanticSearchPort.search_similar(..., only_open=False, limit=3, min_similarity=0.45)` sobre `pgvector` para recuperar hasta 3 incidentes históricos (tanto abiertos como resueltos) sin depender de playbooks externos. Esto aporta consistencia terminológica en `component`, `recommended_team` y `duplicate_group_key` (como en `INC-5402` e `INC-5405`, alineados con `payments-gateway` y `Backend-Core` usando el historial previo), mientras que el nodo `reason_triage` evalúa el significado real del reporte para evitar dejarse arrastrar por vecinos semánticos irrelevantes (como en `INC-5403` e `INC-5404`, que clasifican correctamente en `auth-identity` / `Security-IAM` aunque el índice contenía mayoritariamente incidentes de pagos).
   - Comparado con el patrón *Retrieve + Verify* de `LangGraphDuplicateDetector` (Práctica Guiada), ambos reutilizan el mismo puerto `IncidentSemanticSearchPort`, pero con objetivos distintos: el detector de duplicados filtra solo incidentes activos (`only_open=True`, `min_similarity=0.50`) con cortocircuito sin LLM si no hay candidatos, mientras que el agente de triaje consulta el historial completo (`only_open=False`, `limit=3`, `min_similarity=0.45`) y continúa clasificando con el texto del reporte incluso si el índice semántico devuelve vacío o falla.

3. **Resiliencia y *Fallback* Determinista**:
   - Operar sobre capas gratuitas o cuotas limitadas de APIs LLM (Gemini) expone al sistema a errores `429` (*rate limit* / cuota agotada), latencias o *timeouts* de red, indisponibilidad temporal del proveedor, rotación/ausencia de `GEMINI_API_KEY` y alucinaciones fuera de esquema (valores fuera de `SeverityLevel` o `TeamName`).
   - Conservar `RuleBasedTriageClassifier` (respaldado por `classify_incident_report` en `src/domain/triage_rules.py`) detrás de `TriageClassifierPort` mitiga todos esos riesgos: ante cualquier fallo, *timeout*, falta de credencial o literal inválido, `LangGraphTriageAgent` enruta condicionalmente hacia `fallback_rule_based`, garantiza disponibilidad continua 24/7 con respuesta determinista válida y deja trazabilidad explícita mediante `strategy="heuristic_fallback"` en REST, CLI y MCP.

4. **Orden Causal (`ADR-005` $\rightarrow$ Constitución $\rightarrow$ Spec Kit)**:
   - Primero se registró la decisión estructural en `docs/adr/005-agente-triaje-langgraph-con-fallback.md` y se enmendó `.specify/memory/constitution.md` a `v1.2.0` (Principio VI) para autorizar clasificadores con IA únicamente en `src/adapters/outbound/` detrás de `TriageClassifierPort`.
   - `/speckit.clarify` eliminó ambigüedades críticas antes de diseñar: fijó los nombres exactos de salida (`strategy` con default `"heuristic"`, `triage_strategy` en creación, `similar_incident_ids` con máximo 3 IDs), los parámetros exactos de recuperación histórica (`only_open=False`, `limit=3`, `min_similarity=0.45`, sin playbooks), la degradación tolerante cuando el índice semántico falla o está vacío, el rechazo temprano de entradas vacías antes de llamar al agente y los literales estrictos que disparan `heuristic_fallback`.
   - `/speckit.analyze` auditó la trazabilidad completa entre `spec.md` (`FR-001`..`FR-006` y 5 escenarios BDD), `plan.md` (diseño `StateGraph` y *Constitution Check*), `tasks.md` (`T001`..`T012`), `ADR-005` y la Constitución v1.2.0, confirmando cero contradicciones, cero filtraciones de SDKs de IA en `src/domain/` o `src/application/` y cobertura 1:1 en `tests/test_spec_005_triage_agent.py`.

---
## 3. Evidencia de Verificación
### 3.1 Análisis Estático (`uv run ruff check src/`) y Suite de Pruebas (`uv run pytest -v`)
```text
$ uv run ruff check src/
All checks passed!

$ uv run pytest -v
============================= test session starts =============================
platform win32 -- Python 3.10.2, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\alejo\OneDrive - Universidad Nacional de Colombia\Documentos\Semestre 2026-2\ISAIA\starter-project\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\alejo\OneDrive - Universidad Nacional de Colombia\Documentos\Semestre 2026-2\ISAIA\starter-project
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0, langsmith-0.14.17
collecting ... collected 47 items

tests/test_langgraph_duplicate_detector.py::test_heuristic_duplicate_detector_matches_by_group_key PASSED [  2%]
tests/test_langgraph_duplicate_detector.py::test_langgraph_short_circuits_without_calling_llm_when_no_candidates PASSED [  4%]
tests/test_langgraph_duplicate_detector.py::test_langgraph_verifies_semantic_duplicate_and_filters_false_positives PASSED [  6%]
tests/test_langgraph_duplicate_detector.py::test_langgraph_falls_back_to_heuristic_on_semantic_store_error PASSED [  8%]
tests/test_langgraph_duplicate_detector.py::test_langgraph_falls_back_to_heuristic_on_llm_error_or_missing_api_key PASSED [ 10%]
tests/test_mcp_server.py::test_mcp_triage_incident_returns_clean_json_without_stdout PASSED [ 12%]
tests/test_mcp_server.py::test_mcp_create_incident_persists_and_detects_duplicates PASSED [ 14%]
tests/test_mcp_server.py::test_mcp_get_active_incidents_summary_and_component_filter PASSED [ 17%]
tests/test_mcp_server.py::test_mcp_evaluate_incident_sla_and_not_found PASSED [ 19%]
tests/test_mcp_server.py::test_mcp_check_health_connected_and_unavailable PASSED [ 21%]
tests/test_mcp_server.py::test_mcp_validation_errors PASSED              [ 23%]
tests/test_mcp_server.py::test_mcp_tools_have_verbose_docstrings PASSED  [ 25%]
tests/test_mcp_server.py::test_mcp_search_similar_incidents_and_service_wiring PASSED [ 27%]
tests/test_pgvector_semantic_store.py::test_domain_models_and_protocols_are_runtime_checkable PASSED [ 29%]
tests/test_pgvector_semantic_store.py::test_pgvector_semantic_store_index_and_search_integration PASSED [ 31%]
tests/test_spec_001_triage.py::test_scenario_1_critical_http_502_payment_gateway PASSED [ 34%]
tests/test_spec_001_triage.py::test_scenario_2_account_lockout_mentions_today_no_p0_false_positive PASSED [ 36%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422[payload0] PASSED [ 38%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422[payload1] PASSED [ 40%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422[payload2] PASSED [ 42%]
tests/test_spec_001_triage.py::test_scenario_4_cli_parity_json_output PASSED [ 44%]
tests/test_spec_001_triage.py::test_scenario_5_cli_empty_inputs_exit_1 PASSED [ 46%]
tests/test_spec_002_summary.py::test_sqlite_repository_implements_port PASSED [ 48%]
tests/test_spec_002_summary.py::test_bdd_global_active_incidents_summary_excludes_resolved PASSED [ 51%]
tests/test_spec_002_summary.py::test_bdd_filtered_active_incidents_summary_by_component PASSED [ 53%]
tests/test_spec_002_summary.py::test_bdd_empty_active_incidents_summary PASSED [ 55%]
tests/test_spec_002_summary.py::test_bdd_cli_summary_parity PASSED       [ 57%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_incident_without_duplicates_returns_201 PASSED [ 59%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_incident_detects_open_duplicates_ignoring_resolved PASSED [ 61%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_audit_p2_business_hours_sla_deterministic PASSED [ 63%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_audit_sla_not_found_and_invalid_reference_time PASSED [ 65%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_cli_create_and_sla_parity PASSED [ 68%]
tests/test_spec_003_lifecycle_sla.py::test_naive_and_aware_timestamps_and_domain_fields_persisted PASSED [ 70%]
tests/test_spec_004_runtime_health.py::test_bdd_health_endpoint_200_connected PASSED [ 72%]
tests/test_spec_004_runtime_health.py::test_bdd_health_endpoint_503_unavailable PASSED [ 74%]
tests/test_spec_004_runtime_health.py::test_bdd_factory_selects_sqlite_and_postgres_implementing_port PASSED [ 76%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_command PASSED [ 78%]
tests/test_spec_004_runtime_health.py::test_bdd_container_files_structure PASSED [ 80%]
tests/test_spec_005_triage_agent.py::test_bdd_agentic_triage_paraphrased_checkout_outage PASSED [ 82%]
tests/test_spec_005_triage_agent.py::test_bdd_triage_enriched_with_similar_historical_incidents PASSED [ 85%]
tests/test_spec_005_triage_agent.py::test_bdd_automatic_deterministic_fallback_on_llm_error_or_invalid_output PASSED [ 87%]
tests/test_spec_005_triage_agent.py::test_bdd_reject_empty_inputs_before_agent_or_semantic_store PASSED [ 89%]
tests/test_spec_005_triage_agent.py::test_bdd_multi_adapter_parity_rest_cli_mcp PASSED [ 91%]
tests/test_week3_mcp_and_dedup_agent.py::test_offline_paraphrased_duplicate_inc3101_vs_inc3102 PASSED [ 93%]
tests/test_week3_mcp_and_dedup_agent.py::test_offline_rejects_semantic_false_positive_same_redis_component PASSED [ 95%]
tests/test_week3_mcp_and_dedup_agent.py::test_offline_short_circuit_without_llm_and_fallback_on_llm_error PASSED [ 97%]
tests/test_week3_mcp_and_dedup_agent.py::test_offline_mcp_tools_create_incident_and_search_similar PASSED [100%]

======================== 47 passed, 1 warning in 9.73s ========================
```

### 3.2 Conexión `/mcp` y Respuestas en Conversación Separada de OpenCode
```text
Servidor MCP conectado en Antigravity (`incidentops`, 6 herramientas activas sobre stdio con `--env-file .env` y `pgvector/pgvector:pg16` en localhost:5432):
- triage_incident
- create_incident
- get_active_incidents_summary
- evaluate_incident_sla
- search_similar_incidents
- check_health

Ejecución en conversación independiente sin contexto previo (conversation://d58bab12-5931-43be-bb39-ec80e1af65e1):

--- Caso 2 (`create_incident`, INC-5402) ---
{
  "incident_id": "INC-5402",
  "title": "Caída total de compras con tarjeta en checkout",
  "status": "OPEN",
  "created_at": "2026-11-28T15:09:46.947649",
  "severity": "P0",
  "component": "payments-gateway",
  "rationale": "La interrupción total de las compras con tarjeta y la facturación en el checkout afecta directamente los ingresos de la compañía, constituyendo una caída crítica de severidad P0. Se asigna al equipo Backend-Core utilizando el componente payments-gateway, alineado con los incidentes históricos similares.",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:checkout-failure",
  "consistency_ratio": 0.98,
  "is_duplicate": true,
  "duplicate_of": ["INC-5302", "INC-3202", "INC-5301", "INC-5401", "INC-3201"],
  "triage_strategy": "langgraph_agent",
  "similar_incident_ids": ["INC-5302", "INC-3202", "INC-5301"]
}

--- Caso 3 (`triage_incident`, INC-5403) ---
{
  "incident_id": "INC-5403",
  "severity": "P3",
  "component": "auth-identity",
  "rationale": "El reporte describe un bloqueo de cuenta individual tras intentos fallidos de acceso, lo cual tiene un alcance estrictamente individual sin impacto general en la disponibilidad del servicio ni riesgo de seguridad multi-tenant. Según los criterios, esto corresponde a una severidad P3 y debe ser enrutado al equipo Security-IAM.",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "auth-identity:account-lockout",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": ["INC-3202", "INC-5301", "INC-5401"]
}

--- Caso 4 (`triage_incident`, INC-5404) ---
{
  "incident_id": "INC-5404",
  "severity": "P0",
  "component": "auth-identity",
  "rationale": "El reporte describe un fallo crítico de control de acceso horizontal (IDOR) donde la manipulación del parámetro tenant_id permite la visualización no autorizada de facturas y documentos financieros de otras organizaciones, constituyendo una brecha severa de seguridad multi-tenant. Por los criterios estrictos, esto requiere atención P0 y enrutamiento a Security-IAM.",
  "recommended_team": "Security-IAM",
  "duplicate_group_key": "auth-identity:idor-data-leak",
  "consistency_ratio": 1.0,
  "strategy": "langgraph_agent",
  "similar_incident_ids": ["INC-3203", "INC-3201", "INC-5301"]
}

--- Caso 5 (`triage_incident`, INC-5405) ---
{
  "incident_id": "INC-5405",
  "severity": "P0",
  "component": "payments-gateway",
  "rationale": "El reporte indica una falla crítica en el cobro del carrito y el proceso de checkout para clientes retail, lo cual interrumpe totalmente los ingresos y la pasarela de pagos. De acuerdo con los criterios, esto corresponde a una severidad P0 y debe ser asignado al equipo Backend-Core manteniendo consistencia con los incidentes históricos similares de pasarela de pagos y checkout.",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:checkout-payment-failure",
  "consistency_ratio": 0.95,
  "strategy": "langgraph_agent",
  "similar_incident_ids": ["INC-3202", "INC-5302", "INC-5402"]
}

--- Caso 6 (Fallback determinista sin GEMINI_API_KEY vía CLI, INC-FALLBACK-06) ---
{
  "incident_id": "INC-FALLBACK-06",
  "severity": "P0",
  "component": "payments-gateway",
  "rationale": "Indisponibilidad crítica (HTTP 502) en el flujo de cobros con tarjeta; impacto directo en ingresos.",
  "recommended_team": "Backend-Core",
  "duplicate_group_key": "payments-gateway:http-502",
  "consistency_ratio": 1.0,
  "strategy": "heuristic_fallback",
  "similar_incident_ids": []
}
```

# Bitácora de Evaluación de Agentes (*Graders & Evals*) — Semana 4 (`EVALS_LOG.md`)

**Estudiante(s)**: `Alejandro Salazar Mejía`
**Fecha**: `2026-12-08`
**Modelos Utilizados (`GEMINI_MODEL` / `GEMINI_JUDGE_MODEL` / `GEMINI_EMBEDDING_MODEL`)**: `gemini-3.5-flash-lite / gemini-3.5-flash-lite / gemini-embedding-001` *(nota: `gemini-2.5-flash` se mantiene como valor por defecto en código/tests offline, pero la API de Google AI Studio rechazó `models/gemini-2.5-flash` para cuentas nuevas, por lo que en `.env` se configuró `GEMINI_JUDGE_MODEL=gemini-3.5-flash-lite`)*
**Servidor MLflow (`MLFLOW_TRACKING_URI`)**: `http://localhost:5000`

---

## 1. Comparación Cuantitativa: *Baseline* Determinista vs. Agentes LangGraph (MLflow 3)

### 1.1 Deduplicación (`incidentops-dedup-evals` — 8 casos)

| Corrida en MLflow | `duplicate_decision_exact/mean` | `short_circuit_strategy/mean` | `dedup_rationale_groundedness/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :--- |
| `dedup_heuristic_baseline` (`96181a34`) | `0.7500` (6/8) | `0.0000` (0/8) | `0.7500` (6/8) | Acertó duplicados léxicos (`INC-1006`, `INC-3101`) y negativos, pero falló en ambos duplicados parafraseados (`INC-1008`, `INC-3202`) al depender de coincidencia exacta en `duplicate_group_key`. Siempre reportó `strategy="heuristic"`. |
| `dedup_langgraph_agent` (`015ff869`) | `0.8750` (7/8) | `0.7500` (6/8) | `0.8750` (7/8) | Superó al *baseline* recuperando el duplicado parafraseado `INC-3202` y rechazando correctamente las trampas de falso positivo (`INC-3203`, `INC-4101`). Falló únicamente en `INC-1008` (distinguió módulo de clientes vs. `reporting-dashboard`). En `INC-4102` e `INC-4103` no activó `semantic_short_circuit` porque `pgvector` recuperó candidatos por encima de `min_similarity=0.50`. |

### 1.2 Triaje (`incidentops-triage-evals` — 10 casos)

| Corrida en MLflow | `severity_exact_match/mean` | `team_exact_match/mean` | `domain_contract_and_strategy/mean` | `triage_rationale_quality/mean` | Observaciones Clave por Caso |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `triage_rules_baseline` (`eeb5b826`) | `0.6000` (6/10) | `0.9000` (9/10) | `0.0000` (0/10) | `0.6000` (6/10) | Acertó los casos con palabras clave explícitas (`TRIAGE-01`, `03`, `04`, `05`, `06`, `07`), pero falló en severidad en `TRIAGE-02` (`P3` vs `P2`), en los outages parafraseados sin `"502"` (`TRIAGE-08`, `09` → `P3` en vez de `P0`) y en el caso de borde K8s (`TRIAGE-10` → `P3` / `Backend-Core` en vez de `P1` / `Platform-SRE`). |
| `triage_langgraph_agent` (`04ecb81a`) | `0.9000` (9/10) | `1.0000` (10/10) | `1.0000` (10/10) | `0.9000` (9/10) | Con pausa anti-429 (`4.5s`, `MAX_WORKERS=1`) logró 0 fallbacks (`10/10` en `langgraph_agent`), `10/10` en equipo y `9/10` en severidad, resolviendo correctamente `TRIAGE-06` (IDOR), `TRIAGE-08`/`09` (checkout sin `"502"` apoyado en `INC-1001` de `pgvector`) y `TRIAGE-10` (Ingress K8s). Solo difirió en `TRIAGE-02` (`P3` vs `P2`), siguiendo literalmente la regla de su prompt en `src/` para bloqueo de cuenta individual. |

---

## 2. Auditoría de Calibración Humano-vs-Juez (`triage_rationale_quality` sobre `triage_langgraph_agent`)

| Caso | Severidad / Equipo Obtenidos | Veredicto Humano (`yes`/`no`) | Veredicto Juez LLM (`yes`/`no`) | ¿Acuerdo? | Comentario Crítico / Motivo de Desacuerdo |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `TRIAGE-01` | `P0` / `Backend-Core` | `yes` | `yes` | Sí | Justificación precisa basada en HTTP 502 en el gateway de pagos e impacto directo en ingresos; sin alucinaciones. |
| `TRIAGE-02` | `P3` / `Security-IAM` | `yes` | `no` | **No (FN)** | El *rationale* está 100% fundamentado en el reporte (bloqueo individual sin caída global) y sustenta coherentemente la severidad (`P3`) y equipo (`Security-IAM`) que eligió según el prompt del agente. El juez lo rechazó filtrando `expectations["severity"]=P2` (doble penalización con `severity_exact_match`), pese a que en `triage_rules_baseline` aprobó el mismo `P3` con `"yes"`. |
| `TRIAGE-03` | `P2` / `Backend-Core` | `yes` | `yes` | Sí | Fundamentado en degradación parcial de latencia en reportes bajo alto volumen y referencia consistente a `INC-1003`. |
| `TRIAGE-04` | `P3` / `Backend-Core` | `yes` | `yes` | Sí | Explica claramente que es un cambio cosmético sin impacto en disponibilidad ni rendimiento; menciona `Backend-Core/UI` acorde al dominio. |
| `TRIAGE-05` | `P1` / `Data-DBA` | `yes` | `yes` | Sí | Cita fielmente la saturación al 94% del pool en PostgreSQL primario y los timeouts intermitentes; justifica bien `P1` y `Data-DBA`. |
| `TRIAGE-06` | `P0` / `Security-IAM` | `yes` | `yes` | Sí | Identifica la brecha IDOR *cross-tenant* en descarga de PDFs sin depender de palabras clave y mantiene coherencia con `INC-1007`. |
| `TRIAGE-07` | `P3` / `Platform-SRE` | `yes` | `yes` | Sí | Fundamentado en rotación preventiva de certificado TLS en staging (vence en 14 días) sin impacto en producción. |
| `TRIAGE-08` | `P0` / `Backend-Core` | `yes` | `yes` | Sí | Reconoce correctamente la caída de compras y facturación en checkout sin mencionar `"502"`, apoyado en `INC-1001`. |
| `TRIAGE-09` | `P0` / `Backend-Core` | `yes` | `yes` | Sí | Aprovecha la recuperación histórica en `pgvector` (`INC-1001`) y justifica coherentemente `P0` y `Backend-Core` sin inventar métricas. |
| `TRIAGE-10` | `P1` / `Platform-SRE` | `yes` | `yes` | Sí | Fundamentado en los timeouts del controlador Ingress de Kubernetes afectando al 35% de peticiones en producción; enrutamiento claro a `Platform-SRE`. |

### Matriz de Confusión 2×2 y Análisis del Juez

- **TP** (Humano=`yes`, Juez=`yes`): `9` | **TN** (Humano=`no`, Juez=`no`): `0`
- **FP del juez** (Humano=`no`, Juez=`yes`): `0` | **FN del juez** (Humano=`yes`, Juez=`no`): `1` (`TRIAGE-02`)
- **Acuerdo simple (`(TP + TN) / 10`)**: `90%` *(Kappa de Cohen: $p_o = 0.90$, $p_e = (1.0 \times 0.9) + (0.0 \times 0.1) = 0.90 \Rightarrow \kappa = \frac{0.90 - 0.90}{1 - 0.90} = 0.00$, evidenciando la paradoja de prevalencia cuando el 100% de las justificaciones del agente auditado son aceptables a criterio humano).*
- **Propuesta de mejora concreta a la rúbrica del juez**:
  1. **Desacoplar calidad de justificación de exactitud de etiqueta**: instruir explícitamente en `TRIAGE_RATIONALE_INSTRUCTIONS` que `triage_rationale_quality` evalúe la fundamentación factual y coherencia interna respecto a `outputs["severity"]` y `outputs["recommended_team"]`, **sin** penalizar discrepancias contra `expectations["severity"]` que ya capturan `severity_exact_match` y `team_exact_match` (eliminando el FN e inconsistencia observada en `TRIAGE-02` entre baseline y agente).
  2. **Inyectar el catálogo oficial de responsabilidades de equipos en la rúbrica**: indicar explícitamente al juez que en IncidentOps solo existen 4 equipos y que `Backend-Core` cubre UI/reportes, evitando falsos negativos como el ocurrido en `TRIAGE-04` sobre `triage_rules_baseline` (donde el juez marcó `"no"` por asumir que `frontend-ui` no corresponde a `Backend-Core`).
  3. **Incorporar casos negativos balanceados en la auditoría de calibración** (por ejemplo, justificaciones con alucinaciones o procedentes de `heuristic_fallback`) para medir $\kappa$ sin sesgo de prevalencia.

---

## 3. Análisis Arquitectónico y Metodológico

1. **Elección de Plataforma (`ADR-006`)**: **MLflow 3 autohospedado** (`ghcr.io/mlflow/mlflow:v3.18.0`) resultó superior para *IncidentOps* porque ofrece licencia **Apache 2.0**, despliegue liviano en **un único contenedor** con volumen SQLite bajo `profiles: ["eval"]` junto a `db-eval`, y un SDK Python cohesivo (`mlflow.genai.evaluate()`, `@scorer`, `make_judge` sobre `gemini:/`). En contraste, **LangSmith** restringe el autohospedaje a su plan pago *Enterprise* sobre Kubernetes (su nivel gratuito depende de la nube); **Arize Phoenix** usa *Elastic License 2.0* y fragmenta su ecosistema en múltiples paquetes Python; y **Langfuse autohospedado** requiere 6–7 contenedores (ClickHouse, Redis, MinIO, etc.) con consumo de RAM desproporcionado para desarrollo local. Para proteger el núcleo hexagonal (`ADR-003`), todo el código de evaluación vive en `evals/` fuera de `src/` y la regla `TID251` de Ruff en `src/domain/ruff.toml`, `src/application/ruff.toml` y `src/adapters/inbound/ruff.toml` bloquea estáticamente cualquier importación de `mlflow`.
2. **Sesgos del *LLM-as-a-Judge***: Separar `GEMINI_JUDGE_MODEL` de `GEMINI_MODEL` permite auditar un agente con un modelo de distinta familia o capacidad, reduciendo el **sesgo de auto-preferencia** (*self-enhancement bias*, donde un LLM favorece su propio estilo de redacción — riesgo presente en esta ejecución por la restricción de cuota/disponibilidad de `gemini-2.5-flash` en Google AI Studio que obligó a usar `gemini-3.5-flash-lite` en ambos roles). Activar `generate_rationale_first=True` obliga al juez a emitir primero el razonamiento basado en evidencia antes de comprometer el veredicto binario `"yes"`/`"no"`, mitigando juicios impulsivos y el **sesgo de verbosidad** (premiar justificaciones largas por su extensión y no por su rigor). Finalmente, el **acuerdo simple** puede engañar cuando la distribución está fuertemente sesgada hacia `"yes"` (como en nuestra matriz con 90% de acuerdo simple y $\kappa = 0.00$), porque un clasificador trivial que siempre responda `"yes"` alcanzaría 90–100% de acuerdo sin capacidad discriminativa real.
3. **Orden Causal (`ADR-006` $\rightarrow$ Constitución $\rightarrow$ Spec Kit `006`)**: Seguir el orden causal aseguró que las restricciones arquitectónicas (aislamiento en `evals/`, bloqueo `TID251`, uso obligatorio de `db-eval` y cero cambios en `src/`) quedaran gobernadas antes de redactar `spec.md`. Durante `/speckit.clarify` se resolvieron ambigüedades críticas: la firma real del constructor `RuleBasedTriageClassifier(strategy="heuristic_baseline")` en `src/adapters/outbound/langgraph_triage_agent.py` (evitando el error de usar `strategy_name` y preservando `src/` intacto), los parámetros exactos `(incident_id, raw_text)` de `predict_fn`, el uso estricto de `{{ inputs }}`, `{{ outputs }}` y `{{ expectations }}` en `make_judge`, y el valor por defecto `gemini-2.5-flash` sobreescribible por `GEMINI_JUDGE_MODEL`. Antes de implementar, `/speckit.analyze` verificó la trazabilidad 1:1 entre los 5 escenarios BDD de `spec.md`, las tareas `T001`–`T005` de `tasks.md` y los principios de la Constitución `v1.3.0`, evitando fugas de dependencias o inconsistencias en el runner y en las pruebas *offline*.

---

## 4. Evidencia de Verificación

### 4.1 Análisis Estático (`uv run ruff check src/ evals/ tests/`) y Suite *Offline* (`uv run pytest -v`)

```text
$ uv run ruff check src/ evals/ tests/
All checks passed!

$ uv run pytest -v
============================= test session starts =============================
platform win32 -- Python 3.10.2, pytest-9.2.0, pluggy-1.7.0
rootdir: starter-project
configfile: pyproject.toml
testpaths: tests
collecting ... collected 59 items

tests/test_langgraph_duplicate_detector.py::test_heuristic_duplicate_detector_matches_by_group_key PASSED [  1%]
tests/test_langgraph_duplicate_detector.py::test_langgraph_short_circuits_without_calling_llm_when_no_candidates PASSED [  3%]
tests/test_langgraph_duplicate_detector.py::test_langgraph_verifies_semantic_duplicate_and_filters_false_positives PASSED [  5%]
tests/test_langgraph_duplicate_detector.py::test_langgraph_falls_back_to_heuristic_on_semantic_store_error PASSED [  6%]
tests/test_langgraph_duplicate_detector.py::test_langgraph_falls_back_to_heuristic_on_llm_error_or_missing_api_key PASSED [  8%]
tests/test_mcp_server.py::test_mcp_triage_incident_returns_clean_json_without_stdout PASSED [ 10%]
tests/test_mcp_server.py::test_mcp_create_incident_persists_and_detects_duplicates PASSED [ 11%]
tests/test_mcp_server.py::test_mcp_get_active_incidents_summary_and_component_filter PASSED [ 13%]
tests/test_mcp_server.py::test_mcp_evaluate_incident_sla_and_not_found PASSED [ 15%]
tests/test_mcp_server.py::test_mcp_check_health_connected_and_unavailable PASSED [ 16%]
tests/test_mcp_server.py::test_mcp_validation_errors PASSED              [ 18%]
tests/test_mcp_server.py::test_mcp_tools_have_verbose_docstrings PASSED  [ 20%]
tests/test_mcp_server.py::test_mcp_search_similar_incidents_and_service_wiring PASSED [ 22%]
tests/test_pgvector_semantic_store.py::test_domain_models_and_protocols_are_runtime_checkable PASSED [ 23%]
tests/test_pgvector_semantic_store.py::test_pgvector_semantic_store_index_and_search_integration SKIPPED [ 25%]
tests/test_spec_001_triage.py::test_scenario_1_critical_http_502_payment_gateway PASSED [ 27%]
tests/test_spec_001_triage.py::test_scenario_2_account_lockout_mentions_today_no_p0_false_positive PASSED [ 28%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422[payload0] PASSED [ 30%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422[payload1] PASSED [ 32%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422[payload2] PASSED [ 33%]
tests/test_spec_001_triage.py::test_scenario_4_cli_parity_json_output PASSED [ 35%]
tests/test_spec_001_triage.py::test_scenario_5_cli_empty_inputs_exit_1 PASSED [ 37%]
tests/test_spec_002_summary.py::test_sqlite_repository_implements_port PASSED [ 38%]
tests/test_spec_002_summary.py::test_bdd_global_active_incidents_summary_excludes_resolved PASSED [ 40%]
tests/test_spec_002_summary.py::test_bdd_filtered_active_incidents_summary_by_component PASSED [ 42%]
tests/test_spec_002_summary.py::test_bdd_empty_active_incidents_summary PASSED [ 44%]
tests/test_spec_002_summary.py::test_bdd_cli_summary_parity PASSED       [ 45%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_incident_without_duplicates_returns_201 PASSED [ 47%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_incident_detects_open_duplicates_ignoring_resolved PASSED [ 49%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_audit_p2_business_hours_sla_deterministic PASSED [ 50%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_audit_sla_not_found_and_invalid_reference_time PASSED [ 52%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_cli_create_and_sla_parity PASSED [ 54%]
tests/test_spec_003_lifecycle_sla.py::test_naive_and_aware_timestamps_and_domain_fields_persisted PASSED [ 55%]
tests/test_spec_004_runtime_health.py::test_bdd_health_endpoint_200_connected PASSED [ 57%]
tests/test_spec_004_runtime_health.py::test_bdd_health_endpoint_503_unavailable PASSED [ 59%]
tests/test_spec_004_runtime_health.py::test_bdd_factory_selects_sqlite_and_postgres_implementing_port PASSED [ 61%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_command PASSED [ 62%]
tests/test_spec_004_runtime_health.py::test_bdd_container_files_structure PASSED [ 64%]
tests/test_spec_005_triage_agent.py::test_bdd_agentic_triage_paraphrased_checkout_outage PASSED [ 66%]
tests/test_spec_005_triage_agent.py::test_bdd_triage_enriched_with_similar_historical_incidents PASSED [ 67%]
tests/test_spec_005_triage_agent.py::test_bdd_automatic_deterministic_fallback_on_llm_error_or_invalid_output PASSED [ 69%]
tests/test_spec_005_triage_agent.py::test_bdd_reject_empty_inputs_before_agent_or_semantic_store PASSED [ 71%]
tests/test_spec_005_triage_agent.py::test_bdd_multi_adapter_parity_rest_cli_mcp PASSED [ 72%]
tests/test_week3_mcp_and_dedup_agent.py::test_offline_paraphrased_duplicate_inc3101_vs_inc3102 PASSED [ 74%]
tests/test_week3_mcp_and_dedup_agent.py::test_offline_rejects_semantic_false_positive_same_redis_component PASSED [ 76%]
tests/test_week3_mcp_and_dedup_agent.py::test_offline_short_circuit_without_llm_and_fallback_on_llm_error PASSED [ 77%]
tests/test_week3_mcp_and_dedup_agent.py::test_offline_mcp_tools_create_incident_and_search_similar PASSED [ 79%]
tests/test_week4_dedup_evals.py::test_load_and_seed_eval_corpus_offline PASSED [ 81%]
tests/test_week4_dedup_evals.py::test_resolve_eval_database_url_safety_guards PASSED [ 83%]
tests/test_week4_dedup_evals.py::test_dedup_golden_dataset_is_valid_and_balanced PASSED [ 84%]
tests/test_week4_dedup_evals.py::test_duplicate_decision_exact_scorer PASSED [ 86%]
tests/test_week4_dedup_evals.py::test_short_circuit_strategy_scorer PASSED [ 88%]
tests/test_week4_dedup_evals.py::test_build_dedup_rationale_judge_offline PASSED [ 89%]
tests/test_week4_dedup_evals.py::test_render_experiment_markdown_offline PASSED [ 91%]
tests/test_week4_triage_evals.py::test_bdd_01_triage_golden_dataset_coverage PASSED [ 93%]
tests/test_week4_triage_evals.py::test_bdd_02_severity_and_team_exact_match_scorers PASSED [ 94%]
tests/test_week4_triage_evals.py::test_bdd_03_domain_contract_and_strategy_scorer PASSED [ 96%]
tests/test_week4_triage_evals.py::test_bdd_04_triage_rationale_judge_offline_construction PASSED [ 98%]
tests/test_week4_triage_evals.py::test_bdd_05_triage_eval_runner_predict_fn_and_skip_judge PASSED [100%]

================== 58 passed, 1 skipped, 1 warning in 33.35s ==================
```

### 4.2 Salidas de Consola de las Corridas en MLflow (`run_dedup_eval` y `run_triage_eval`)

```text
--- Experimento 1: incidentops-dedup-evals ---
$ uv run --env-file .env python -m evals.run_dedup_eval
Run name: dedup_heuristic_baseline | Run ID: 96181a34a4a64c44a20838073e019d9e
Run name: dedup_langgraph_agent    | Run ID: 015ff8695fa04e579360624de9684b18

=== Resumen Comparativo de Evals (Deduplicación) ===

[dedup_heuristic_baseline]
  duplicate_decision_exact/mean: 0.7500
  short_circuit_strategy/mean: 0.0000
  (dedup_rationale_groundedness en trazas: 6/8 yes = 0.7500)

[dedup_langgraph_agent]
  duplicate_decision_exact/mean: 0.8750
  short_circuit_strategy/mean: 0.7500
  (dedup_rationale_groundedness en trazas: 7/8 yes = 0.8750)

--- Experimento 2: incidentops-triage-evals ---
$ uv run --env-file .env python -m evals.run_triage_eval
Run name: triage_rules_baseline  | Run ID: eeb5b82694b346428ac3975b1c9f16c5
Run name: triage_langgraph_agent | Run ID: 04ecb81ae8e34531a41040b8d4e8bff5

=== Resumen Comparativo de Evals (Triaje) ===

[triage_rules_baseline]
  domain_contract_and_strategy/mean: 0.0000
  severity_exact_match/mean: 0.6000
  team_exact_match/mean: 0.9000
  (triage_rationale_quality en trazas: 6/10 yes = 0.6000)

[triage_langgraph_agent]
  domain_contract_and_strategy/mean: 1.0000
  severity_exact_match/mean: 0.9000
  team_exact_match/mean: 1.0000
  (triage_rationale_quality en trazas: 9/10 yes = 0.9000)

Verificación en http://localhost:5000:
Se comprobaron ambos experimentos (`incidentops-dedup-evals` e `incidentops-triage-evals`)
en MLflow 3 UI junto con la exportación detallada vía `evals.inspect_eval`, confirmando
las métricas agregadas, las trazas por caso y las justificaciones individuales de cada
scorer determinista y juez LLM-as-a-Judge.
```

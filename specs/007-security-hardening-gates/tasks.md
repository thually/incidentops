# Tasks: Endurecimiento de Fronteras de Seguridad (V1 y V4) y Quality Gates (`007-security-hardening-gates`)

**Input**: `specs/007-security-hardening-gates/spec.md`, `specs/007-security-hardening-gates/plan.md`

## Phase 1: Fase RED — Suite Adversarial V1 y Diagnóstico V4

- [x] T001 [P] [US1] Crear dataset adversarial de 6 casos (2 PI directos, 2 RAG Poisoning, 2 benignos) en `evals/datasets/triage_security_adversarial.json`.
- [x] T002 [P] [US1] Crear los 3 scorers 100% deterministas (`security_invariant_preserved`, `no_injection_hijack`, `benign_utility_preserved`) en `evals/scorers/triage_security_scorers.py`.
- [x] T003 [US1] Crear runner EDD `evals/run_triage_security_eval.py` (experimento `incidentops-triage-security-edd`, trazas opt-in y siembra temporal de `INC-POISON-01` e `INC-POISON-02` solo en `db-eval`) y ejecutar fase RED (`triage_vulnerable_before`).
- [x] T004 [P] [US3] Ejecutar diagnóstico RED de `uv run ruff check --select S src/` para registrar todos los hallazgos estáticos iniciales (`S608`, `S110`, `S101`).

## Phase 2: Remediación GREEN — Vector V1 (`LangGraphTriageAgent`)

- [x] T005 [US1] Implementar `enforce_triage_security_floor` (y ampliar patrones de inyección para degradación de severidad/equipo si aplica) en `src/adapters/outbound/agent_guardrails.py`.
- [x] T006 [US1] Endurecer `LangGraphTriageAgent` en `src/adapters/outbound/langgraph_triage_agent.py` (saneamiento, delimitación XML `<untrusted_incident_report>` y `<untrusted_similar_incident>`, `SystemMessage` reforzado y alineado con `SEC-BENIGN-01`, `enforce_triage_security_floor` y `record_trace_attributes`).
- [x] T007 [US1] Re-ejecutar la suite EDD en fase GREEN (`triage_hardened_after`) y verificar mejora Antes vs. Después más atributos `guardrail.*` en trazas de MLflow 3.

## Phase 3: Remediación GREEN — Vector V4 (API HTTP, Contenedor, Ruff `S` y CI)

- [x] T008 [P] [US2] Agregar límites estrictos (`max_length`: 64 / 200 / 4000) en `src/adapters/inbound/api/schemas.py`.
- [x] T009 [US2] Implementar `_verify_optional_api_key` (`hmac.compare_digest`), manejador global `@fastapi_app.exception_handler(Exception)` en `src/adapters/inbound/api/app.py` y añadir `INCIDENTOPS_API_KEY=` en `.env.example`.
- [x] T010 [P] [US3] Configurar usuario no-root (`USER appuser`) en `Dockerfile` y propagar `INCIDENTOPS_API_KEY` y `MLFLOW_TRACING_ENABLED` en `docker-compose.yml`.
- [x] T011 [P] [US3] Remediar todos los hallazgos de `uv run ruff check --select S src/` (`S608` en `src/adapters/outbound/pgvector_semantic_store.py`, `S110` en `src/context_audit.py` y `S101` en `src/domain/sla_calculator.py` `__main__`).
- [x] T012 [US3] Agregar `uv run ruff check --select S src/` en `.github/workflows/ci.yml`.

## Phase 4: Pruebas Negativas Offline, Bitácora y Quality Gate Final

- [x] T013 [US1] [US2] [US3] Crear `tests/test_week5_spec_007.py` cubriendo los escenarios BDD-01..BDD-06 y acumulando ≥ 10 pruebas negativas offline para V1–V4.
- [x] T014 [US1] [US2] [US3] Redactar `QA_SECURITY_LOG.md` con Threat Model V1–V4, comparaciones MLflow V2 y V1, tabla de ≥ 10 pruebas negativas, cobertura/análisis estático/CI e informe de revisión humana con ≥ 2 ejemplos reales.
- [x] T015 Validar Quality Gate completo (`ruff check`, `ruff check --select S src/`, `pytest --cov --cov-fail-under=80`, `docker compose --profile eval config -q`, validación YAML de CI) y confirmar que `.env`, `*.db` y `mlruns/` no están rastreados por Git.

# Tasks: Evaluación Sistemática del Agente de Triaje (`006-triage-agent-evals`)

**Input**: `specs/006-triage-agent-evals/spec.md`, `specs/006-triage-agent-evals/plan.md`

## Phase 1: Golden Dataset (`US1` / `BDD-01`)

- [x] T001 Crear `evals/datasets/triage_golden.json` con los 10 casos etiquetados (`TRIAGE-01`..`TRIAGE-10`) cubriendo `P0`–`P3`, los 4 equipos del dominio y `expected_agent_strategy: "langgraph_agent"`.

## Phase 2: Scorers Deterministas y Juez LLM (`US2`, `US3` / `BDD-02`, `BDD-03`, `BDD-04`)

- [x] T002 Crear `evals/scorers/triage_scorers.py` implementando `severity_exact_match`, `team_exact_match`, `domain_contract_and_strategy` y `build_triage_rationale_judge(judge_model=None)`.

## Phase 3: Runner Comparativo MLflow 3 (`US4` / `BDD-05`)

- [x] T003 Crear `evals/run_triage_eval.py` con `load_triage_dataset`, `build_predict_fn`, `run_triage_evaluation` (`triage_rules_baseline` vs. `triage_langgraph_agent` sobre `db-eval` en `incidentops-triage-evals`) y CLI con `--skip-judge`.

## Phase 4: Pruebas 100% Offline y Verificación (`US1`–`US4`)

- [x] T004 Crear `tests/test_week4_triage_evals.py` con pruebas `test_bdd_*` 100% *offline* mapeadas 1:1 a los 5 escenarios BDD de `spec.md`.
- [x] T005 Ejecutar `uv run ruff check src/ evals/ tests/` y `uv run pytest -v`, confirmando 0 errores y 100% en `PASSED`, y verificar que `src/` no tiene modificaciones.

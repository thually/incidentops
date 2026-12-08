# Implementation Plan: Evaluación Sistemática del Agente de Triaje (`006-triage-agent-evals`)

**Branch**: `006-triage-agent-evals` | **Date**: 2026-12-08 | **Spec**: `specs/006-triage-agent-evals/spec.md`

## Summary

Implementar la suite reproducible de evaluación en MLflow 3 para comparar cuantitativamente el clasificador determinista heredado (`RuleBasedTriageClassifier`) frente al agente de triaje (`LangGraphTriageAgent`) sobre 10 casos dorados (`TRIAGE-01`..`TRIAGE-10`), combinando 3 *scorers* deterministas (`severity_exact_match`, `team_exact_match`, `domain_contract_and_strategy`), un juez *LLM-as-a-Judge* parametrizado (`triage_rationale_quality`), un corredor comparativo aislado sobre `db-eval` (`evals/run_triage_eval.py`) y pruebas 100% *offline* (`tests/test_week4_triage_evals.py`).

## Technical Context

- **Language/Version**: Python `>=3.10` (`uv`)
- **Primary Dependencies**: `mlflow>=3.14.0` (confinado exclusivamente a `evals/`), `pytest`, `ruff`
- **Storage**: `db-eval` (`pgvector/pgvector:pg16` en `:5433`, aislado vía `EVAL_DATABASE_URL` y `evals/seed_corpus.py`) + servidor `mlflow` (`:5000`, backend SQLite en contenedor)
- **Testing**: `uv run pytest -v` (100% *offline* para `tests/test_week4_triage_evals.py`)
- **Constraints**: Cero modificaciones en `src/`; `mlflow` bloqueado por Ruff (`TID251`) en `src/domain/`, `src/application/` y `src/adapters/inbound/`.

## Constitution Check (`v1.3.0`)

- **Principio I y II (Hexagonal)**: `evals/` reside fuera de `src/` y solo consume adaptadores de salida y puertos sin modificar `src/`. Cumple.
- **Principio IV (BDD + Offline)**: 5 escenarios BDD en `spec.md` mapeados 1:1 a pruebas `test_bdd_*` 100% *offline* en `tests/test_week4_triage_evals.py`. Cumple.
- **Principio V (Ruff)**: Validado con `uv run ruff check src/ evals/ tests/`. Cumple.
- **Principio VII (`ADR-006`)**: Evalúa contra `profiles: ["eval"]` (`db-eval` + `mlflow`), combina *scorers* deterministas + juez parametrizado (`GEMINI_JUDGE_MODEL`) y mantiene pruebas *offline*. Cumple.

## Project Structure

```text
evals/
├── datasets/
│   └── triage_golden.json          # 10 casos etiquetados TRIAGE-01..TRIAGE-10
├── scorers/
│   └── triage_scorers.py           # 3 @scorer deterministas + build_triage_rationale_judge
└── run_triage_eval.py              # Corredor comparativo MLflow 3 (triage_rules_baseline vs triage_langgraph_agent)

tests/
└── test_week4_triage_evals.py      # 5 pruebas BDD 100% offline
```

## Design Contracts

1. **`evals/datasets/triage_golden.json`**:
   - Lista JSON de 10 objetos `{"inputs": {"incident_id": "TRIAGE-XX", "raw_text": "..."}, "expectations": {"severity": "...", "recommended_team": "...", "expected_agent_strategy": "langgraph_agent", "category": "...", "rationale_notes": "..."}}`.
2. **`evals/scorers/triage_scorers.py`**:
   - `severity_exact_match(outputs, expectations) -> Feedback`
   - `team_exact_match(outputs, expectations) -> Feedback`
   - `domain_contract_and_strategy(outputs, expectations) -> Feedback`
   - `build_triage_rationale_judge(judge_model: str | None = None)` usando `make_judge(..., model=f"gemini:/{model_name}", feedback_value_type=Literal["yes", "no"], generate_rationale_first=True)` y solo `{{ inputs }}`, `{{ outputs }}`, `{{ expectations }}`.
3. **`evals/run_triage_eval.py`**:
   - `load_triage_dataset(dataset_path=DEFAULT_DATASET_PATH)`
   - `build_predict_fn(classifier: TriageClassifierPort)` con parámetros exactos `(incident_id: str, raw_text: str)`
   - `run_triage_evaluation(skip_judge=False, tracking_uri=None, dataset_path=DEFAULT_DATASET_PATH)`
   - Instancia `RuleBasedTriageClassifier(strategy="heuristic_baseline")` y `LangGraphTriageAgent(semantic_store=PgVectorIncidentSemanticStore(eval_dsn))` tras `prepare_eval_environment()`.

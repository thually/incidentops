"""Runner de evaluación en MLflow 3: RuleBasedTriageClassifier vs LangGraphTriageAgent."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path
from typing import Any, Callable

import mlflow

from evals.scorers.triage_scorers import (
    build_triage_rationale_judge,
    domain_contract_and_strategy,
    severity_exact_match,
    team_exact_match,
)
from evals.seed_corpus import prepare_eval_environment, resolve_eval_database_url
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
)
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.application.ports import TriageClassifierPort

DEFAULT_DATASET_PATH = Path("evals/datasets/triage_golden.json")
DEFAULT_TRACKING_URI = "http://localhost:5000"
EXPERIMENT_NAME = "incidentops-triage-evals"


def load_triage_dataset(
    dataset_path: Path | str = DEFAULT_DATASET_PATH,
) -> list[dict[str, Any]]:
    """Carga el golden dataset en el formato requerido por mlflow.genai.evaluate."""
    path = Path(dataset_path)
    raw_cases: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return [
        {
            "inputs": case["inputs"],
            "expectations": case["expectations"],
        }
        for case in raw_cases
    ]


def build_predict_fn(
    classifier: TriageClassifierPort,
    *,
    delay_seconds: float = 0.0,
) -> Callable[[str, str], dict[str, Any]]:
    """Construye predict_fn con las 2 llaves exactas desempaquetadas por MLflow 3 (**inputs)."""

    @mlflow.trace(name="triage_predict")
    def predict_fn(incident_id: str, raw_text: str) -> dict[str, Any]:
        if delay_seconds > 0:
            time.sleep(delay_seconds)
        result = classifier.classify(
            incident_id=incident_id,
            raw_text=raw_text,
        )
        return {
            "incident_id": result.incident_id,
            "severity": result.severity,
            "recommended_team": result.recommended_team,
            "component": result.component,
            "duplicate_group_key": result.duplicate_group_key,
            "rationale": result.rationale,
            "strategy": result.strategy,
            "similar_incident_ids": list(result.similar_incident_ids),
        }

    return predict_fn


def build_triage_scorers(
    *,
    skip_judge: bool = False,
    judge_model: str | None = None,
) -> list[Any]:
    """Construye la lista de scorers deterministas y (opcionalmente) el juez LLM."""
    scorers: list[Any] = [
        severity_exact_match,
        team_exact_match,
        domain_contract_and_strategy,
    ]
    if not skip_judge:
        scorers.append(build_triage_rationale_judge(judge_model=judge_model))
    return scorers


def _print_comparison_summary(results: dict[str, dict[str, Any]]) -> None:
    print("\n=== Resumen Comparativo de Evals (Triaje) ===")
    for run_name, metrics in results.items():
        print(f"\n[{run_name}]")
        if not metrics:
            print("  (sin métricas agregadas)")
            continue
        for key in sorted(metrics):
            value = metrics[key]
            if isinstance(value, float):
                print(f"  {key}: {value:.4f}")
            else:
                print(f"  {key}: {value}")


def run_triage_evaluation(
    *,
    skip_judge: bool = False,
    tracking_uri: str | None = None,
    dataset_path: Path | str = DEFAULT_DATASET_PATH,
    judge_model: str | None = None,
    delay_seconds: float = 4.5,
) -> dict[str, dict[str, Any]]:
    """Ejecuta las dos corridas comparativas en MLflow 3 sobre db-eval aislado."""
    os.environ.setdefault("MLFLOW_GENAI_EVAL_MAX_WORKERS", "1")
    resolved_uri = (
        tracking_uri or os.getenv("MLFLOW_TRACKING_URI") or DEFAULT_TRACKING_URI
    )
    mlflow.set_tracking_uri(resolved_uri)
    mlflow.set_experiment(EXPERIMENT_NAME)

    eval_dsn = resolve_eval_database_url()
    prepare_eval_environment()

    eval_data = load_triage_dataset(dataset_path=dataset_path)
    scorers = build_triage_scorers(skip_judge=skip_judge, judge_model=judge_model)

    semantic_store = PgVectorIncidentSemanticStore(eval_dsn)
    classifiers: dict[str, tuple[TriageClassifierPort, float]] = {
        "triage_rules_baseline": (
            RuleBasedTriageClassifier(strategy="heuristic_baseline"),
            0.0,
        ),
        "triage_langgraph_agent": (
            LangGraphTriageAgent(semantic_store=semantic_store),
            delay_seconds,
        ),
    }

    summary: dict[str, dict[str, Any]] = {}
    for run_name, (classifier, run_delay) in classifiers.items():
        predict_fn = build_predict_fn(classifier, delay_seconds=run_delay)
        with mlflow.start_run(run_name=run_name):
            eval_result = mlflow.genai.evaluate(
                data=eval_data,
                predict_fn=predict_fn,
                scorers=scorers,
            )
            summary[run_name] = dict(eval_result.metrics or {})

    _print_comparison_summary(summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Ejecuta la evaluación comparativa en MLflow 3 entre "
            "RuleBasedTriageClassifier y LangGraphTriageAgent."
        )
    )
    parser.add_argument(
        "--skip-judge",
        action="store_true",
        help="Ejecuta solo los 3 scorers deterministas sin invocar al juez LLM.",
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="URI de MLflow (por defecto MLFLOW_TRACKING_URI o http://localhost:5000).",
    )
    parser.add_argument(
        "--dataset",
        default=str(DEFAULT_DATASET_PATH),
        help="Ruta al archivo JSON del golden dataset de triaje.",
    )
    parser.add_argument(
        "--judge-model",
        default=None,
        help="Modelo Gemini para el juez LLM (por defecto GEMINI_JUDGE_MODEL).",
    )
    parser.add_argument(
        "--delay-seconds",
        type=float,
        default=4.5,
        help="Pausa en segundos entre llamadas del agente para respetar límites RPM.",
    )
    args = parser.parse_args()
    run_triage_evaluation(
        skip_judge=args.skip_judge,
        tracking_uri=args.tracking_uri,
        dataset_path=args.dataset,
        judge_model=args.judge_model,
        delay_seconds=args.delay_seconds,
    )


if __name__ == "__main__":
    main()

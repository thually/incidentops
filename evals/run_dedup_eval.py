"""Runner de evaluación en MLflow 3: HeuristicDuplicateDetector vs LangGraphDuplicateDetector."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Callable

import mlflow

from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)
from evals.seed_corpus import prepare_eval_environment, resolve_eval_database_url
from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.langgraph_duplicate_detector import (
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.application.ports import DuplicateDetectorPort

DEFAULT_DATASET_PATH = Path("evals/datasets/dedup_golden.json")
DEFAULT_TRACKING_URI = "http://localhost:5000"
EXPERIMENT_NAME = "incidentops-dedup-evals"


def load_dedup_dataset(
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
    detector: DuplicateDetectorPort,
) -> Callable[[str, str, str, str], dict[str, Any]]:
    """Construye predict_fn con las 4 llaves exactas desempaquetadas por MLflow 3 (**inputs)."""

    def predict_fn(
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> dict[str, Any]:
        result = detector.detect_open_duplicates(
            incident_id=incident_id,
            title=title,
            raw_text=raw_text,
            duplicate_group_key=duplicate_group_key,
        )
        return {
            "is_duplicate": result.is_duplicate,
            "duplicate_of": list(result.duplicate_of),
            "strategy": result.strategy,
            "rationale": result.rationale,
            "candidate_ids": list(result.candidate_ids),
        }

    return predict_fn


def _print_comparison_summary(results: dict[str, dict[str, Any]]) -> None:
    print("\n=== Resumen Comparativo de Evals (Deduplicación) ===")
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


def run_dedup_evaluation(
    *,
    skip_judge: bool = False,
    dataset_path: Path | str = DEFAULT_DATASET_PATH,
) -> dict[str, dict[str, Any]]:
    """Prepara db-eval y ejecuta las dos corridas comparativas en MLflow 3."""
    tracking_uri = os.getenv("MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI).strip()
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(EXPERIMENT_NAME)

    eval_dsn = resolve_eval_database_url()
    seeded_ids = prepare_eval_environment()

    repository = create_repository(database_url=eval_dsn)
    semantic_store = PgVectorIncidentSemanticStore(dsn=eval_dsn)

    eval_data = load_dedup_dataset(dataset_path=dataset_path)
    scorers: list[Any] = [duplicate_decision_exact, short_circuit_strategy]
    if not skip_judge:
        scorers.append(build_dedup_rationale_judge())

    gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    judge_model = (
        "skipped"
        if skip_judge
        else os.getenv("GEMINI_JUDGE_MODEL", "gemini-2.5-flash")
    )

    runs_spec: list[tuple[str, DuplicateDetectorPort, dict[str, Any]]] = [
        (
            "dedup_heuristic_baseline",
            HeuristicDuplicateDetector(repository=repository),
            {
                "detector": "HeuristicDuplicateDetector",
                "dataset": str(dataset_path),
                "dataset_size": len(eval_data),
                "seed_corpus_size": len(seeded_ids),
                "judge_model": judge_model,
            },
        ),
        (
            "dedup_langgraph_agent",
            LangGraphDuplicateDetector(
                semantic_store=semantic_store,
                repository=repository,
            ),
            {
                "detector": "LangGraphDuplicateDetector",
                "gemini_model": gemini_model,
                "dataset": str(dataset_path),
                "dataset_size": len(eval_data),
                "seed_corpus_size": len(seeded_ids),
                "judge_model": judge_model,
            },
        ),
    ]

    summary: dict[str, dict[str, Any]] = {}
    for run_name, detector, params in runs_spec:
        with mlflow.start_run(run_name=run_name):
            mlflow.log_params(params)
            eval_result = mlflow.genai.evaluate(
                data=eval_data,
                predict_fn=build_predict_fn(detector),
                scorers=scorers,
            )
            summary[run_name] = dict(eval_result.metrics)

    _print_comparison_summary(summary)
    return summary


def main() -> None:
    """Punto de entrada CLI para ejecutar la suite de evaluación de deduplicación."""
    parser = argparse.ArgumentParser(
        description="Ejecuta la evaluación comparativa de deduplicación en MLflow 3."
    )
    parser.add_argument(
        "--skip-judge",
        action="store_true",
        help="Omite el juez LLM-as-a-Judge para corridas rápidas solo deterministas.",
    )
    args = parser.parse_args()
    run_dedup_evaluation(skip_judge=args.skip_judge)


if __name__ == "__main__":
    main()

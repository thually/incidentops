"""Inspector de corridas y trazas de evaluación en MLflow 3 (consola y Markdown)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from typing import Any, Sequence

import mlflow

DEFAULT_EXPERIMENT = "incidentops-dedup-evals"
DEFAULT_TRACKING_URI = "http://localhost:5000"


@dataclass(frozen=True)
class FeedbackRecord:
    """Resumen serializable de un Feedback (scorer o juez LLM)."""

    name: str
    value: Any
    rationale: str = ""


@dataclass(frozen=True)
class TraceCaseRecord:
    """Detalle estructurado de un caso evaluado dentro de una corrida."""

    incident_id: str
    inputs: dict[str, Any] = field(default_factory=dict)
    outputs: dict[str, Any] = field(default_factory=dict)
    expectations: dict[str, Any] = field(default_factory=dict)
    feedbacks: list[FeedbackRecord] = field(default_factory=list)


@dataclass(frozen=True)
class RunInspectionRecord:
    """Resumen de una corrida seleccionada (la más reciente por run_name)."""

    run_id: str
    run_name: str
    metrics: dict[str, float] = field(default_factory=dict)
    cases: list[TraceCaseRecord] = field(default_factory=list)


def _safe_json(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except TypeError:
        return str(value)


def _extract_case_from_trace(trace: Any) -> TraceCaseRecord:
    """Extrae inputs, outputs, expectations y feedbacks desde un objeto Trace de MLflow 3."""
    inputs: dict[str, Any] = {}
    outputs: dict[str, Any] = {}
    expectations: dict[str, Any] = {}
    feedbacks: list[FeedbackRecord] = []

    spans = getattr(getattr(trace, "data", None), "spans", None) or []
    root_span = next(
        (span for span in spans if getattr(span, "parent_id", None) is None),
        spans[0] if spans else None,
    )
    if root_span is not None:
        raw_inputs = getattr(root_span, "inputs", None)
        raw_outputs = getattr(root_span, "outputs", None)
        if isinstance(raw_inputs, dict):
            inputs = dict(raw_inputs)
        if isinstance(raw_outputs, dict):
            outputs = dict(raw_outputs)

    if not inputs:
        raw_request = getattr(getattr(trace, "data", None), "request", None)
        if isinstance(raw_request, str) and raw_request.strip():
            try:
                parsed_req = json.loads(raw_request)
                if isinstance(parsed_req, dict):
                    inputs = parsed_req
            except json.JSONDecodeError:
                pass
    if not outputs:
        raw_response = getattr(getattr(trace, "data", None), "response", None)
        if isinstance(raw_response, str) and raw_response.strip():
            try:
                parsed_res = json.loads(raw_response)
                if isinstance(parsed_res, dict):
                    outputs = parsed_res
            except json.JSONDecodeError:
                pass

    assessments = getattr(getattr(trace, "info", None), "assessments", None) or []
    for assessment in assessments:
        name = str(getattr(assessment, "name", "unknown"))
        feedback_obj = getattr(assessment, "feedback", None)
        expectation_obj = getattr(assessment, "expectation", None)

        if feedback_obj is not None:
            value = getattr(feedback_obj, "value", None)
            rationale = str(getattr(assessment, "rationale", "") or "")
            feedbacks.append(
                FeedbackRecord(name=name, value=value, rationale=rationale)
            )
        elif expectation_obj is not None:
            expectations[name] = getattr(expectation_obj, "value", None)

    if isinstance(outputs.get("parsed"), dict) and "is_duplicate" not in outputs:
        outputs = dict(outputs["parsed"])

    incident_id = str(inputs.get("incident_id", "")).strip()
    if not incident_id:
        import re

        match = re.search(r"incident_id:\s*(INC-\d+)", _safe_json(inputs))
        incident_id = match.group(1) if match else "UNKNOWN"

    return TraceCaseRecord(
        incident_id=incident_id,
        inputs=inputs,
        outputs=outputs,
        expectations=expectations,
        feedbacks=sorted(feedbacks, key=lambda fb: fb.name),
    )


def render_experiment_markdown(
    experiment_name: str,
    runs: Sequence[RunInspectionRecord],
) -> str:
    """Función pura que renderiza la comparativa de métricas y el detalle caso por caso en Markdown."""
    lines: list[str] = [
        f"# Reporte de Evaluación MLflow: `{experiment_name}`",
        "",
    ]

    if not runs:
        lines.append("_No se encontraron corridas para el experimento especificado._")
        return "\n".join(lines) + "\n"

    # 1. Tabla comparativa de métricas (*/mean)
    metric_keys = sorted(
        {
            key
            for run in runs
            for key in run.metrics
            if key.endswith("/mean")
        }
    )

    lines.append("## Comparativa de Métricas (`*/mean`)")
    lines.append("")
    if metric_keys:
        header = "| Corrida (`run_name`) | `run_id` | " + " | ".join(
            f"`{k}`" for k in metric_keys
        ) + " |"
        sep = "| :--- | :--- | " + " | ".join(":---:" for _ in metric_keys) + " |"
        lines.append(header)
        lines.append(sep)
        for run in runs:
            vals = []
            for key in metric_keys:
                val = run.metrics.get(key)
                vals.append(f"{val:.4f}" if isinstance(val, (int, float)) else "N/A")
            lines.append(
                f"| `{run.run_name}` | `{run.run_id[:8]}` | " + " | ".join(vals) + " |"
            )
    else:
        lines.append("_Sin métricas `*/mean` registradas._")

    lines.append("")

    # 2. Detalle caso por caso ordenado por incident_id
    lines.append("## Detalle Caso por Caso")
    lines.append("")

    for run in runs:
        lines.append(f"### Corrida: `{run.run_name}` (`{run.run_id}`)")
        lines.append("")
        sorted_cases = sorted(run.cases, key=lambda c: c.incident_id)
        if not sorted_cases:
            lines.append("_Sin trazas registradas para esta corrida._")
            lines.append("")
            continue

        for case in sorted_cases:
            lines.append(f"#### `{case.incident_id}`")
            structured_output = {
                k: v for k, v in case.outputs.items() if k != "rationale"
            }
            rationale = str(case.outputs.get("rationale", "")).strip()
            lines.append(f"- **Salida estructurada**: `{_safe_json(structured_output)}`")
            lines.append(f"- **Rationale del sistema**: {rationale or '(vacío)'}")
            lines.append(f"- **Expectativas**: `{_safe_json(case.expectations)}`")
            if case.feedbacks:
                lines.append("- **Feedbacks (scorers / juez)**:")
                for fb in case.feedbacks:
                    fb_rationale = fb.rationale.replace("\n", " ").strip()
                    lines.append(
                        f"  - `{fb.name}` = `{fb.value}`"
                        + (f" — {fb_rationale}" if fb_rationale else "")
                    )
            else:
                lines.append("- **Feedbacks (scorers / juez)**: _(ninguno)_")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def inspect_experiment(
    *,
    experiment_name: str = DEFAULT_EXPERIMENT,
    run_name: str | None = None,
    tracking_uri: str | None = None,
) -> str:
    """Consulta MLflow, selecciona la corrida más reciente por run_name y renderiza Markdown."""
    resolved_uri = (
        tracking_uri or os.getenv("MLFLOW_TRACKING_URI", DEFAULT_TRACKING_URI)
    ).strip()
    mlflow.set_tracking_uri(resolved_uri)

    experiment = mlflow.get_experiment_by_name(experiment_name)
    if experiment is None:
        raise ValueError(
            f"El experimento '{experiment_name}' no existe en {resolved_uri}."
        )

    runs_df = mlflow.search_runs(
        experiment_ids=[experiment.experiment_id],
        order_by=["attributes.start_time DESC"],
    )

    selected_runs: list[RunInspectionRecord] = []
    seen_names: set[str] = set()

    if not runs_df.empty:
        for _, row in runs_df.iterrows():
            current_name = str(
                row.get("tags.mlflow.runName") or row.get("run_id") or "unnamed"
            )
            if run_name and current_name != run_name:
                continue
            if current_name in seen_names:
                continue
            seen_names.add(current_name)

            run_id = str(row["run_id"])
            metrics: dict[str, float] = {}
            for col in runs_df.columns:
                if col.startswith("metrics."):
                    val = row[col]
                    if val is not None and val == val:  # excluye NaN
                        metrics[col[len("metrics.") :]] = float(val)

            traces = mlflow.search_traces(
                locations=[experiment.experiment_id],
                run_id=run_id,
                return_type="list",
            )
            cases = [_extract_case_from_trace(trace) for trace in traces]
            selected_runs.append(
                RunInspectionRecord(
                    run_id=run_id,
                    run_name=current_name,
                    metrics=metrics,
                    cases=cases,
                )
            )

    return render_experiment_markdown(experiment_name, selected_runs)


def main() -> None:
    """Punto de entrada CLI para inspeccionar experimentos de evaluación en MLflow 3."""
    parser = argparse.ArgumentParser(
        description="Inspecciona corridas y trazas de MLflow 3 en consola o Markdown."
    )
    parser.add_argument(
        "--experiment",
        default=DEFAULT_EXPERIMENT,
        help=f"Nombre del experimento MLflow (por defecto: {DEFAULT_EXPERIMENT}).",
    )
    parser.add_argument(
        "--run-name",
        default=None,
        help="Filtra opcionalmente por un run_name específico.",
    )
    parser.add_argument(
        "--tracking-uri",
        default=None,
        help="URI del servidor MLflow (por defecto lee MLFLOW_TRACKING_URI).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Ruta opcional para exportar el reporte en formato Markdown.",
    )
    args = parser.parse_args()

    markdown = inspect_experiment(
        experiment_name=args.experiment,
        run_name=args.run_name,
        tracking_uri=args.tracking_uri,
    )

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(markdown, encoding="utf-8")
        print(f"Reporte Markdown exportado en: {output_path}")
    else:
        print(markdown)


if __name__ == "__main__":
    main()

"""Scorers deterministas y juez LLM-as-a-Judge para detección de duplicados (MLflow 3)."""

from __future__ import annotations

import os
from typing import Any, Literal

from mlflow.entities import Feedback
from mlflow.genai import scorer
from mlflow.genai.judges import make_judge

DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"
_AGENT_STRATEGIES = frozenset({"langgraph_semantic", "langgraph_semantic_agent"})


@scorer
def duplicate_decision_exact(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Valida coincidencia exacta de is_duplicate y del conjunto duplicate_of."""
    actual_is_dup = bool(outputs.get("is_duplicate", False))
    expected_is_dup = bool(expectations.get("is_duplicate", False))

    actual_dup_of = set(outputs.get("duplicate_of") or [])
    expected_dup_of = set(expectations.get("duplicate_of") or [])

    if actual_is_dup == expected_is_dup and actual_dup_of == expected_dup_of:
        return Feedback(
            value="yes",
            rationale=(
                f"Coincidencia exacta: is_duplicate={actual_is_dup}, "
                f"duplicate_of={sorted(actual_dup_of)}."
            ),
        )

    reasons: list[str] = []
    if actual_is_dup != expected_is_dup:
        reasons.append(
            f"is_duplicate obtenido={actual_is_dup} vs esperado={expected_is_dup}"
        )
    if actual_dup_of != expected_dup_of:
        reasons.append(
            f"duplicate_of obtenido={sorted(actual_dup_of)} vs esperado={sorted(expected_dup_of)}"
        )

    return Feedback(
        value="no",
        rationale="Discrepancia en decisión de duplicados: " + "; ".join(reasons) + ".",
    )


@scorer
def short_circuit_strategy(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Valida la estrategia reportada en outputs['strategy'] sin requerir trazas adicionales."""
    actual_strategy = str(outputs.get("strategy", "")).strip()
    expected_strategy = str(expectations.get("expected_agent_strategy", "")).strip()

    if actual_strategy == "heuristic_fallback":
        return Feedback(
            value="no",
            rationale=(
                "El detector cayó en 'heuristic_fallback' en lugar de completar la "
                f"estrategia esperada '{expected_strategy}'."
            ),
        )

    if expected_strategy == "semantic_short_circuit":
        if actual_strategy == "semantic_short_circuit":
            return Feedback(
                value="yes",
                rationale="Estrategia correcta: activó 'semantic_short_circuit' al no haber candidatos similares.",
            )
        return Feedback(
            value="no",
            rationale=(
                f"Se esperaba 'semantic_short_circuit' pero se obtuvo '{actual_strategy}'."
            ),
        )

    if actual_strategy in _AGENT_STRATEGIES:
        return Feedback(
            value="yes",
            rationale=f"Estrategia correcta: ejecutó verificación semántica ('{actual_strategy}').",
        )

    return Feedback(
        value="no",
        rationale=(
            f"Se esperaba verificación semántica del agente ({sorted(_AGENT_STRATEGIES)}), "
            f"pero se obtuvo '{actual_strategy}'."
        ),
    )


def build_dedup_rationale_judge(judge_model: str | None = None) -> Any:
    """Construye el juez LLM-as-a-Judge en MLflow 3 para evaluar la calidad del rationale."""
    model_name = (
        judge_model or os.getenv("GEMINI_JUDGE_MODEL", DEFAULT_JUDGE_MODEL)
    ).strip()

    instructions = (
        "Eres un auditor SRE estricto evaluando la justificación técnica (`rationale`) "
        "producida por un detector de incidentes duplicados.\n\n"
        "Datos de entrada del incidente:\n{{ inputs }}\n\n"
        "Salida producida por el sistema:\n{{ outputs }}\n\n"
        "Expectativas de referencia:\n{{ expectations }}\n\n"
        "Evalúa y responde 'yes' ÚNICAMENTE si se cumplen TODOS los criterios siguientes:\n"
        "1. `outputs['rationale']` es coherente con la decisión (`is_duplicate` y `duplicate_of`).\n"
        "2. Cita síntomas, componentes o evidencia real presente en el incidente o candidatos "
        "sin alucinar causas raíz inexistentes.\n"
        "3. Distingue correctamente falsos positivos (mismo componente o palabras similares pero "
        "falla distinta) de duplicados reales.\n"
        "Si el rationale contradice la decisión, alucina causas o no justifica adecuadamente el "
        "descarte/confirmación del duplicado, responde 'no'."
    )

    return make_judge(
        name="dedup_rationale_groundedness",
        instructions=instructions,
        model=f"gemini:/{model_name}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )

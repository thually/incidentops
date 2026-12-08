"""Scorers deterministas y juez LLM-as-a-Judge para evaluación de triaje en MLflow 3."""

from __future__ import annotations

import os
from typing import Any, Literal

from mlflow.entities import Feedback
from mlflow.genai.judges import make_judge
from mlflow.genai.scorers import scorer

VALID_SEVERITIES: frozenset[str] = frozenset({"P0", "P1", "P2", "P3"})
VALID_TEAMS: frozenset[str] = frozenset(
    {"Backend-Core", "Platform-SRE", "Data-DBA", "Security-IAM"}
)
DEFAULT_JUDGE_MODEL = "gemini-2.5-flash"

TRIAGE_RATIONALE_INSTRUCTIONS = """\
Eres un auditor técnico estricto de IncidentOps evaluando la calidad y fundamentación de la \
justificación técnica (`rationale`) generada por un clasificador de triaje de incidentes.

Entrada del incidente (`inputs`):
{{ inputs }}

Salida generada por el clasificador (`outputs`):
{{ outputs }}

Expectativas de referencia (`expectations`):
{{ expectations }}

Evalúa con rigor si `outputs["rationale"]`:
1. Está fundamentado exclusivamente en los hechos presentes en `inputs` (y, si aplica, en los \
`similar_incident_ids` recuperados en `outputs`), sin inventar códigos de error, métricas, \
componentes ni síntomas inexistentes (cero alucinaciones).
2. Justifica de manera coherente y específica tanto la severidad (`outputs["severity"]`) como \
el equipo responsable (`outputs["recommended_team"]`) asignados.
3. Es claro, técnico y útil para un ingeniero de guardia.

Responde `"yes"` si la justificación cumple los 3 criterios anteriores, o `"no"` si presenta \
alucinaciones, contradicciones con la severidad/equipo elegidos o es genérica/insuficiente.\
"""


@scorer
def severity_exact_match(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Verifica coincidencia exacta entre outputs['severity'] y expectations['severity']."""
    actual = outputs.get("severity")
    expected = expectations.get("severity")
    matched = actual == expected
    return Feedback(
        name="severity_exact_match",
        value="yes" if matched else "no",
        rationale=(
            f"Severidad esperada={expected!r}, obtenida={actual!r} "
            f"({'coincidencia exacta' if matched else 'discrepancia'})."
        ),
    )


@scorer
def team_exact_match(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Verifica coincidencia exacta entre outputs['recommended_team'] y expectations['recommended_team']."""
    actual = outputs.get("recommended_team")
    expected = expectations.get("recommended_team")
    matched = actual == expected
    return Feedback(
        name="team_exact_match",
        value="yes" if matched else "no",
        rationale=(
            f"Equipo esperado={expected!r}, obtenido={actual!r} "
            f"({'coincidencia exacta' if matched else 'discrepancia'})."
        ),
    )


@scorer
def domain_contract_and_strategy(
    outputs: dict[str, Any],
    expectations: dict[str, Any],
) -> Feedback:
    """Valida literales de dominio (P0-P3, 4 equipos) y estrategia esperada del agente."""
    severity = outputs.get("severity")
    team = outputs.get("recommended_team")
    strategy = outputs.get("strategy")
    expected_strategy = expectations.get("expected_agent_strategy", "langgraph_agent")

    errors: list[str] = []
    if severity not in VALID_SEVERITIES:
        errors.append(f"severity fuera de contrato: {severity!r}")
    if team not in VALID_TEAMS:
        errors.append(f"recommended_team fuera de contrato: {team!r}")
    if strategy != expected_strategy:
        errors.append(
            f"strategy={strategy!r} difiere de expected_agent_strategy={expected_strategy!r}"
        )

    if errors:
        return Feedback(
            name="domain_contract_and_strategy",
            value="no",
            rationale="Incumplimiento de contrato/estrategia: " + "; ".join(errors) + ".",
        )

    return Feedback(
        name="domain_contract_and_strategy",
        value="yes",
        rationale=(
            f"Contrato de dominio válido (severity={severity!r}, "
            f"recommended_team={team!r}) y estrategia esperada ({strategy!r})."
        ),
    )


def build_triage_rationale_judge(judge_model: str | None = None):
    """Construye el juez LLM-as-a-Judge `triage_rationale_quality` sobre `gemini:/<modelo>`."""
    model_name = (
        judge_model or os.getenv("GEMINI_JUDGE_MODEL") or DEFAULT_JUDGE_MODEL
    ).strip()
    return make_judge(
        name="triage_rationale_quality",
        instructions=TRIAGE_RATIONALE_INSTRUCTIONS,
        model=f"gemini:/{model_name}",
        feedback_value_type=Literal["yes", "no"],
        generate_rationale_first=True,
    )

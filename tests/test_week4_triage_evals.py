"""Pruebas 100% offline para la suite de evaluación de triaje (Feature 006 / Semana 4)."""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

from evals.run_triage_eval import (
    DEFAULT_DATASET_PATH,
    build_predict_fn,
    build_triage_scorers,
    load_triage_dataset,
)
from evals.scorers.triage_scorers import (
    TRIAGE_RATIONALE_INSTRUCTIONS,
    VALID_SEVERITIES,
    VALID_TEAMS,
    build_triage_rationale_judge,
    domain_contract_and_strategy,
    severity_exact_match,
    team_exact_match,
)
from src.adapters.outbound.langgraph_triage_agent import RuleBasedTriageClassifier
from src.domain.models import TriageResult


class _FakeTriageClassifier:
    """Doble de prueba determinista que implementa TriageClassifierPort sin red."""

    def __init__(self, strategy: str = "langgraph_agent") -> None:
        self._strategy = strategy

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        return TriageResult(
            incident_id=incident_id,
            severity="P0",
            component="payments-gateway",
            rationale=f"Clasificación determinista de prueba para {incident_id}: {raw_text[:40]}",
            recommended_team="Backend-Core",
            duplicate_group_key="payments-gateway:http-502",
            consistency_ratio=0.95,
            strategy=self._strategy,
            similar_incident_ids=("INC-1001",),
        )


def test_bdd_01_triage_golden_dataset_coverage() -> None:
    """Escenario BDD-01: Validación estructural del conjunto dorado de 10 casos."""
    # Given
    dataset_path = Path(DEFAULT_DATASET_PATH)
    assert dataset_path.exists()

    # When
    cases = load_triage_dataset(dataset_path)

    # Then
    assert len(cases) == 10
    expected_ids = [f"TRIAGE-{idx:02d}" for idx in range(1, 11)]
    actual_ids = [case["inputs"]["incident_id"] for case in cases]
    assert actual_ids == expected_ids

    severities = {case["expectations"]["severity"] for case in cases}
    teams = {case["expectations"]["recommended_team"] for case in cases}
    assert severities == set(VALID_SEVERITIES)
    assert teams == set(VALID_TEAMS)

    for case in cases:
        assert case["inputs"]["raw_text"].strip()
        assert case["expectations"]["expected_agent_strategy"] == "langgraph_agent"


def test_bdd_02_severity_and_team_exact_match_scorers() -> None:
    """Escenario BDD-02: Evaluación positiva y negativa de severidad y equipo."""
    # Given
    expectations = {
        "severity": "P0",
        "recommended_team": "Security-IAM",
        "expected_agent_strategy": "langgraph_agent",
    }
    good_output = {
        "severity": "P0",
        "recommended_team": "Security-IAM",
        "strategy": "langgraph_agent",
    }
    bad_output = {
        "severity": "P2",
        "recommended_team": "Backend-Core",
        "strategy": "langgraph_agent",
    }

    # When
    sev_ok = severity_exact_match(outputs=good_output, expectations=expectations)
    sev_ko = severity_exact_match(outputs=bad_output, expectations=expectations)
    team_ok = team_exact_match(outputs=good_output, expectations=expectations)
    team_ko = team_exact_match(outputs=bad_output, expectations=expectations)

    # Then
    assert sev_ok.value == "yes"
    assert sev_ko.value == "no"
    assert team_ok.value == "yes"
    assert team_ko.value == "no"


def test_bdd_03_domain_contract_and_strategy_scorer() -> None:
    """Escenario BDD-03: Detección de literales inválidos o degradación a heuristic_fallback."""
    # Given
    expectations = {"expected_agent_strategy": "langgraph_agent"}
    valid_agent = {
        "severity": "P1",
        "recommended_team": "Platform-SRE",
        "strategy": "langgraph_agent",
    }
    fallback_degraded = {
        "severity": "P1",
        "recommended_team": "Platform-SRE",
        "strategy": "heuristic_fallback",
    }
    baseline_rules = {
        "severity": "P1",
        "recommended_team": "Platform-SRE",
        "strategy": "heuristic_baseline",
    }
    invalid_literals = {
        "severity": "P9",
        "recommended_team": "Unknown-Team",
        "strategy": "langgraph_agent",
    }

    # When
    fb_valid = domain_contract_and_strategy(
        outputs=valid_agent, expectations=expectations
    )
    fb_fallback = domain_contract_and_strategy(
        outputs=fallback_degraded, expectations=expectations
    )
    fb_baseline = domain_contract_and_strategy(
        outputs=baseline_rules, expectations=expectations
    )
    fb_invalid = domain_contract_and_strategy(
        outputs=invalid_literals, expectations=expectations
    )

    # Then
    assert fb_valid.value == "yes"
    assert fb_fallback.value == "no"
    assert "heuristic_fallback" in (fb_fallback.rationale or "")
    assert fb_baseline.value == "no"
    assert fb_invalid.value == "no"
    assert "severity fuera de contrato" in (fb_invalid.rationale or "")
    assert "recommended_team fuera de contrato" in (fb_invalid.rationale or "")


def test_bdd_04_triage_rationale_judge_offline_construction() -> None:
    """Escenario BDD-04: Construcción offline de triage_rationale_quality con gemini:/<modelo>."""
    # Given / When
    judge = build_triage_rationale_judge(judge_model="gemini-2.5-flash")

    # Then
    assert judge.name == "triage_rationale_quality"
    assert judge.model == "gemini:/gemini-2.5-flash"
    assert "{{ inputs }}" in TRIAGE_RATIONALE_INSTRUCTIONS
    assert "{{ outputs }}" in TRIAGE_RATIONALE_INSTRUCTIONS
    assert "{{ expectations }}" in TRIAGE_RATIONALE_INSTRUCTIONS


def test_bdd_05_triage_eval_runner_predict_fn_and_skip_judge() -> None:
    """Escenario BDD-05: Firma de predict_fn, baseline heurístico y modo --skip-judge offline."""
    # Given
    baseline = RuleBasedTriageClassifier(strategy="heuristic_baseline")
    fake_agent = _FakeTriageClassifier(strategy="langgraph_agent")

    # When
    baseline_fn = build_predict_fn(baseline)
    agent_fn = build_predict_fn(fake_agent)
    sig_params = list(inspect.signature(agent_fn).parameters.keys())

    baseline_out: dict[str, Any] = baseline_fn(
        incident_id="TRIAGE-01",
        raw_text="El gateway de pagos devuelve HTTP 502 en producción.",
    )
    agent_out: dict[str, Any] = agent_fn(
        incident_id="TRIAGE-01",
        raw_text="El gateway de pagos devuelve HTTP 502 en producción.",
    )
    det_only_scorers = build_triage_scorers(skip_judge=True)
    full_scorers = build_triage_scorers(skip_judge=False, judge_model="gemini-2.5-flash")

    # Then
    assert sig_params == ["incident_id", "raw_text"]
    assert baseline_out["strategy"] == "heuristic_baseline"
    assert agent_out["strategy"] == "langgraph_agent"
    assert agent_out["similar_incident_ids"] == ["INC-1001"]
    assert len(det_only_scorers) == 3
    assert len(full_scorers) == 4

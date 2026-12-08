"""Pruebas automatizadas 100% offline para la suite de evals de deduplicación (Semana 4)."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from typing import Any, List, Optional

import pytest

from evals.inspect_eval import (
    FeedbackRecord,
    RunInspectionRecord,
    TraceCaseRecord,
    render_experiment_markdown,
)
from evals.scorers.dedup_scorers import (
    build_dedup_rationale_judge,
    duplicate_decision_exact,
    short_circuit_strategy,
)
from evals.seed_corpus import (
    EXCLUDED_DUPLICATE_IDS,
    SEED_INCIDENT_IDS,
    load_seed_corpus,
    resolve_eval_database_url,
    seed_eval_corpus,
)
from src.domain.models import Incident, IncidentStatus, SimilarIncidentMatch


class _InMemoryRepository:
    def __init__(self) -> None:
        self.saved: dict[str, tuple[Incident, str]] = {}

    def save_incident(self, incident: Incident, duplicate_group_key: str = "") -> None:
        self.saved[incident.incident_id] = (incident, duplicate_group_key)

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        pair = self.saved.get(incident_id)
        return pair[0] if pair else None

    def find_open_duplicates(self, duplicate_group_key: str) -> List[Incident]:
        return [
            inc
            for inc, key in self.saved.values()
            if key == duplicate_group_key and inc.status == "OPEN"
        ]

    def list_active_incidents(
        self, component_filter: Optional[str] = None
    ) -> List[Incident]:
        return [
            inc
            for inc, _ in self.saved.values()
            if component_filter is None or inc.component == component_filter
        ]

    def check_health(self) -> bool:
        return True


class _InMemorySemanticStore:
    def __init__(self) -> None:
        self.indexed: dict[str, dict[str, Any]] = {}

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        self.indexed[incident_id] = {
            "title": title,
            "raw_text": raw_text,
            "component": component,
            "status": status,
        }

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        del query_text, limit, only_open, exclude_incident_id, min_similarity
        return []


def test_load_and_seed_eval_corpus_offline() -> None:
    records = load_seed_corpus()
    ids = [item["incident_id"] for item in records]

    assert len(records) == 8
    assert tuple(ids) == SEED_INCIDENT_IDS
    for excluded_id in EXCLUDED_DUPLICATE_IDS:
        assert excluded_id not in ids

    inc_1001 = next(item for item in records if item["incident_id"] == "INC-1001")
    assert inc_1001["duplicate_group_key"] == "payments-gateway:http-502-outage"

    repo = _InMemoryRepository()
    store = _InMemorySemanticStore()
    seeded_ids = seed_eval_corpus(repository=repo, semantic_store=store)

    assert seeded_ids == list(SEED_INCIDENT_IDS)
    assert len(repo.saved) == 8
    assert len(store.indexed) == 8
    assert "INC-1006" not in repo.saved
    assert "INC-1008" not in store.indexed


def test_resolve_eval_database_url_safety_guards() -> None:
    valid_url = "postgresql://incidentops:incidentops@localhost:5433/incidentops_eval"
    app_url = "postgresql://incidentops:incidentops@localhost:5432/incidentops"

    assert (
        resolve_eval_database_url(
            eval_database_url=valid_url,
            app_database_url=app_url,
        )
        == valid_url
    )

    with pytest.raises(ValueError, match="no está configurada"):
        resolve_eval_database_url(eval_database_url="", app_database_url=app_url)

    with pytest.raises(ValueError, match="terminar en '_eval'"):
        resolve_eval_database_url(eval_database_url=app_url, app_database_url=app_url)

    with pytest.raises(ValueError, match="no puede coincidir"):
        resolve_eval_database_url(
            eval_database_url=valid_url,
            app_database_url=valid_url,
        )

    with pytest.raises(ValueError, match="esquema PostgreSQL"):
        resolve_eval_database_url(
            eval_database_url="sqlite:///incidentops_eval.db",
            app_database_url=app_url,
        )


def test_dedup_golden_dataset_is_valid_and_balanced() -> None:
    dataset_path = Path("evals/datasets/dedup_golden.json")
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))

    assert len(cases) == 8
    categories = Counter(case["category"] for case in cases)
    assert len(categories) == 4
    assert all(count == 2 for count in categories.values())

    for case in cases:
        assert {"case_id", "category", "inputs", "expectations"} <= set(case.keys())
        assert {
            "incident_id",
            "title",
            "raw_text",
            "duplicate_group_key",
        } == set(case["inputs"].keys())
        assert {
            "is_duplicate",
            "duplicate_of",
            "expected_agent_strategy",
            "notes",
        } <= set(case["expectations"].keys())


def test_duplicate_decision_exact_scorer() -> None:
    fb_yes = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
        expectations={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
    )
    assert fb_yes.value == "yes"
    assert fb_yes.rationale

    fb_no_flag = duplicate_decision_exact(
        outputs={"is_duplicate": False, "duplicate_of": []},
        expectations={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
    )
    assert fb_no_flag.value == "no"

    fb_no_ids = duplicate_decision_exact(
        outputs={"is_duplicate": True, "duplicate_of": ["INC-1003"]},
        expectations={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
    )
    assert fb_no_ids.value == "no"


def test_short_circuit_strategy_scorer() -> None:
    fb_short_yes = short_circuit_strategy(
        outputs={"strategy": "semantic_short_circuit"},
        expectations={"expected_agent_strategy": "semantic_short_circuit"},
    )
    assert fb_short_yes.value == "yes"

    fb_short_no = short_circuit_strategy(
        outputs={"strategy": "langgraph_semantic"},
        expectations={"expected_agent_strategy": "semantic_short_circuit"},
    )
    assert fb_short_no.value == "no"

    fb_agent_yes = short_circuit_strategy(
        outputs={"strategy": "langgraph_semantic"},
        expectations={"expected_agent_strategy": "langgraph_semantic_agent"},
    )
    assert fb_agent_yes.value == "yes"

    fb_fallback_no = short_circuit_strategy(
        outputs={"strategy": "heuristic_fallback"},
        expectations={"expected_agent_strategy": "langgraph_semantic_agent"},
    )
    assert fb_fallback_no.value == "no"


def test_build_dedup_rationale_judge_offline() -> None:
    judge = build_dedup_rationale_judge(judge_model="gemini-2.5-flash")
    assert judge.name == "dedup_rationale_groundedness"
    assert judge.model == "gemini:/gemini-2.5-flash"


def test_render_experiment_markdown_offline() -> None:
    runs = [
        RunInspectionRecord(
            run_id="abcdef1234567890",
            run_name="dedup_langgraph_agent",
            metrics={
                "duplicate_decision_exact/mean": 0.875,
                "short_circuit_strategy/mean": 0.75,
            },
            cases=[
                TraceCaseRecord(
                    incident_id="INC-1006",
                    outputs={
                        "is_duplicate": True,
                        "duplicate_of": ["INC-1001"],
                        "strategy": "langgraph_semantic",
                        "rationale": "Misma caída HTTP 502 en pagos.",
                    },
                    expectations={"is_duplicate": True, "duplicate_of": ["INC-1001"]},
                    feedbacks=[
                        FeedbackRecord(
                            name="duplicate_decision_exact",
                            value="yes",
                            rationale="Coincidencia exacta.",
                        )
                    ],
                )
            ],
        )
    ]

    md = render_experiment_markdown("incidentops-dedup-evals", runs)
    assert "# Reporte de Evaluación MLflow: `incidentops-dedup-evals`" in md
    assert "| `dedup_langgraph_agent` | `abcdef12` | 0.8750 | 0.7500 |" in md
    assert "#### `INC-1006`" in md
    assert "Misma caída HTTP 502 en pagos." in md
    assert "`duplicate_decision_exact` = `yes` — Coincidencia exacta." in md

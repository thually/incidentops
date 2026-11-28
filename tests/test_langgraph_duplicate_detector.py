"""Pruebas unitarias deterministas para HeuristicDuplicateDetector y LangGraphDuplicateDetector."""

from datetime import datetime
from typing import Any

from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.langgraph_duplicate_detector import (
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.application.ports import DuplicateDetectorPort
from src.domain.models import Incident, IncidentStatus, SimilarIncidentMatch


class FakeSemanticStore:
    """Doble de pruebas para IncidentSemanticSearchPort."""

    def __init__(
        self,
        matches: list[SimilarIncidentMatch] | None = None,
        error: Exception | None = None,
    ) -> None:
        self._matches = matches or []
        self._error = error
        self.calls: list[dict[str, Any]] = []

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        del incident_id, title, raw_text, component, status

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        self.calls.append(
            {
                "query_text": query_text,
                "limit": limit,
                "only_open": only_open,
                "exclude_incident_id": exclude_incident_id,
                "min_similarity": min_similarity,
            }
        )
        if self._error is not None:
            raise self._error
        return list(self._matches)


class FakeStructuredRunnable:
    """Simula el runnable retornado por llm.with_structured_output(...)."""

    def __init__(self, response: Any = None, error: Exception | None = None) -> None:
        self._response = response
        self._error = error
        self.invoke_count = 0

    def invoke(self, messages: Any) -> Any:
        del messages
        self.invoke_count += 1
        if self._error is not None:
            raise self._error
        return self._response


class FakeChatLLM:
    """Doble de ChatGoogleGenerativeAI para pruebas sin red."""

    def __init__(self, runnable: FakeStructuredRunnable) -> None:
        self._runnable = runnable

    def with_structured_output(self, schema: Any) -> FakeStructuredRunnable:
        del schema
        return self._runnable


def _seed_payment_incident(repo) -> None:
    repo.save_incident(
        Incident(
            incident_id="INC-1001",
            title="Error 502 en pasarela de pagos",
            component="payments-gateway",
            severity="P0",
            status="OPEN",
            created_at=datetime(2026, 11, 5, 8, 15, 0),
            recommended_team="Backend-Core",
            duplicate_group_key="payments-gateway:http-502",
        ),
        duplicate_group_key="payments-gateway:http-502",
    )


def test_heuristic_duplicate_detector_matches_by_group_key():
    """HeuristicDuplicateDetector cumple DuplicateDetectorPort y detecta por clave exacta."""
    repo = create_repository("sqlite:///:memory:")
    _seed_payment_incident(repo)

    detector = HeuristicDuplicateDetector(repository=repo)
    assert isinstance(detector, DuplicateDetectorPort)

    result = detector.detect_open_duplicates(
        incident_id="INC-1006",
        title="Otra caída 502",
        raw_text="Error 502 en pagos",
        duplicate_group_key="payments-gateway:http-502",
    )
    assert result.is_duplicate is True
    assert result.duplicate_of == ["INC-1001"]
    assert result.strategy == "heuristic"


def test_langgraph_short_circuits_without_calling_llm_when_no_candidates():
    """Si no hay candidatos semánticos, termina con semantic_short_circuit y 0 llamadas al LLM."""
    repo = create_repository("sqlite:///:memory:")
    store = FakeSemanticStore(matches=[])
    runnable = FakeStructuredRunnable(response={"is_duplicate": True, "duplicate_of": [], "rationale": ""})
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        repository=repo,
        llm=FakeChatLLM(runnable),
    )
    assert isinstance(detector, DuplicateDetectorPort)

    result = detector.detect_open_duplicates(
        incident_id="INC-9001",
        title="Botón verde",
        raw_text="Cambiar color de botón CSV",
        duplicate_group_key="frontend-ui:ui-enhancement",
    )
    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.strategy == "semantic_short_circuit"
    assert result.candidate_ids == []
    assert runnable.invoke_count == 0
    assert store.calls[0]["min_similarity"] == 0.50


def test_langgraph_verifies_semantic_duplicate_and_filters_false_positives():
    """verify_duplicates confirma duplicados reales y filtra falsos positivos o IDs inventados."""
    repo = create_repository("sqlite:///:memory:")
    candidates = [
        SimilarIncidentMatch(
            incident_id="INC-1001",
            title="Error 502 en pasarela de pagos",
            component="payments-gateway",
            status="OPEN",
            similarity_score=0.84,
            snippet="El gateway de pagos devuelve HTTP 502 en cobros con tarjeta.",
        ),
        SimilarIncidentMatch(
            incident_id="INC-1007",
            title="Fuga IDOR en reportes PDF",
            component="reporting-api",
            status="OPEN",
            similarity_score=0.52,
            snippet="Al cambiar company_id se ven facturas de otra empresa.",
        ),
    ]
    store = FakeSemanticStore(matches=candidates)
    runnable = FakeStructuredRunnable(
        response={
            "is_duplicate": True,
            "duplicate_of": ["INC-1001", "INC-INVENTADO"],
            "rationale": "Ambos incidentes describen la imposibilidad de pagar con tarjeta.",
        }
    )
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        repository=repo,
        llm=FakeChatLLM(runnable),
    )

    result = detector.detect_open_duplicates(
        incident_id="INC-3102",
        title="Fallo al finalizar compra en checkout",
        raw_text="Los clientes reportan que no pueden completar compras con tarjeta.",
        duplicate_group_key="backend-service:general-inquiry",
    )
    assert result.is_duplicate is True
    assert result.duplicate_of == ["INC-1001"]
    assert result.strategy == "langgraph_semantic"
    assert result.candidate_ids == ["INC-1001", "INC-1007"]
    assert runnable.invoke_count == 1


def test_langgraph_falls_back_to_heuristic_on_semantic_store_error():
    """Si falla el store semántico, transiciona a fallback_heuristic."""
    repo = create_repository("sqlite:///:memory:")
    _seed_payment_incident(repo)
    store = FakeSemanticStore(error=RuntimeError("pgvector connection refused"))
    runnable = FakeStructuredRunnable()
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        repository=repo,
        llm=FakeChatLLM(runnable),
    )

    result = detector.detect_open_duplicates(
        incident_id="INC-3101",
        title="Error 502 en pasarela de pagos",
        raw_text="HTTP 502 en cobros con tarjeta",
        duplicate_group_key="payments-gateway:http-502",
    )
    assert result.is_duplicate is True
    assert result.duplicate_of == ["INC-1001"]
    assert result.strategy == "heuristic_fallback"
    assert runnable.invoke_count == 0


def test_langgraph_falls_back_to_heuristic_on_llm_error_or_missing_api_key(monkeypatch):
    """Ante error del LLM o ausencia de GEMINI_API_KEY, transiciona a fallback_heuristic."""
    repo = create_repository("sqlite:///:memory:")
    _seed_payment_incident(repo)
    candidates = [
        SimilarIncidentMatch(
            incident_id="INC-1001",
            title="Error 502 en pasarela de pagos",
            component="payments-gateway",
            status="OPEN",
            similarity_score=0.81,
            snippet="HTTP 502 en cobros con tarjeta.",
        )
    ]

    # Caso 1: excepción / timeout en el LLM
    detector_err = LangGraphDuplicateDetector(
        semantic_store=FakeSemanticStore(matches=candidates),
        repository=repo,
        llm=FakeChatLLM(FakeStructuredRunnable(error=TimeoutError("LLM timeout"))),
    )
    res_err = detector_err.detect_open_duplicates(
        incident_id="INC-3101",
        title="Error 502",
        raw_text="HTTP 502 en pagos",
        duplicate_group_key="payments-gateway:http-502",
    )
    assert res_err.is_duplicate is True
    assert res_err.duplicate_of == ["INC-1001"]
    assert res_err.strategy == "heuristic_fallback"

    # Caso 2: falta GEMINI_API_KEY
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    detector_no_key = LangGraphDuplicateDetector(
        semantic_store=FakeSemanticStore(matches=candidates),
        repository=repo,
        llm=None,
        api_key="",
    )
    res_no_key = detector_no_key.detect_open_duplicates(
        incident_id="INC-3101",
        title="Error 502",
        raw_text="HTTP 502 en pagos",
        duplicate_group_key="payments-gateway:http-502",
    )
    assert res_no_key.is_duplicate is True
    assert res_no_key.duplicate_of == ["INC-1001"]
    assert res_no_key.strategy == "heuristic_fallback"

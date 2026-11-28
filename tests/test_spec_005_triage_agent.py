"""Pruebas de aceptación BDD 100% offline para la Feature 005 (specs/005-langgraph-triage-agent/spec.md)."""

import json
import math
from pathlib import Path
import re
from typing import Any

from fastapi.testclient import TestClient
import pytest
from typer.testing import CliRunner

from src.adapters.inbound import cli as cli_module
from src.adapters.inbound import mcp_server
from src.adapters.inbound.api.app import create_app
from src.adapters.outbound.factory import create_incident_service
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
)
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentSemanticSearchPort, TriageClassifierPort
from src.application.services import IncidentService
from src.domain.models import IncidentStatus, SimilarIncidentMatch

_CONCEPT_LEXICON: dict[str, tuple[str, ...]] = {
    "payments": (
        "pago",
        "pagos",
        "pagar",
        "cobro",
        "cobros",
        "tarjeta",
        "checkout",
        "compra",
        "compras",
        "pasarela",
        "gateway",
        "502",
        "transacciones",
    ),
    "security": (
        "idor",
        "company_id",
        "facturas",
        "otra",
        "organizacion",
        "autorizacion",
        "permiso",
        "fuga",
    ),
    "redis": ("redis", "jwt", "sesion", "sesiones", "cache", "memoria"),
    "database": ("postgres", "postgresql", "pool", "conexiones", "timeout", "bd"),
}


def _embed_text(text: str) -> list[float]:
    tokens = set(re.findall(r"[a-z0-9_]+", text.lower()))
    vector: list[float] = []
    for keywords in _CONCEPT_LEXICON.values():
        hits = sum(1 for kw in keywords if kw in tokens)
        vector.append(float(hits))
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0.0:
        return [0.0 for _ in vector]
    return [v / norm for v in vector]


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    return sum(a * b for a, b in zip(vec_a, vec_b))


class InMemoryCosineSemanticStore:
    """Doble en memoria de IncidentSemanticSearchPort con similitud coseno en Python."""

    def __init__(self, *, fail_on_search: bool = False) -> None:
        self._records: dict[str, dict[str, Any]] = {}
        self.fail_on_search = fail_on_search
        self.search_calls: list[dict[str, Any]] = []

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        self._records[incident_id] = {
            "incident_id": incident_id,
            "title": title,
            "raw_text": raw_text,
            "component": component,
            "status": status,
            "embedding": _embed_text(f"{title} {raw_text}"),
        }

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        self.search_calls.append(
            {
                "query_text": query_text,
                "limit": limit,
                "only_open": only_open,
                "exclude_incident_id": exclude_incident_id,
                "min_similarity": min_similarity,
            }
        )
        if self.fail_on_search:
            raise RuntimeError("pgvector temporalmente no disponible")

        query_vec = _embed_text(query_text)
        matches: list[SimilarIncidentMatch] = []
        for rec in self._records.values():
            if exclude_incident_id and rec["incident_id"] == exclude_incident_id:
                continue
            if only_open and rec["status"] not in {
                "OPEN",
                "IN_PROGRESS",
                "ESCALATION_REQUIRED",
            }:
                continue
            score = _cosine_similarity(query_vec, rec["embedding"])
            if score >= min_similarity:
                matches.append(
                    SimilarIncidentMatch(
                        incident_id=rec["incident_id"],
                        title=rec["title"],
                        component=rec["component"],
                        status=rec["status"],
                        similarity_score=round(score, 4),
                        snippet=rec["raw_text"][:200],
                    )
                )

        matches.sort(key=lambda item: (-item.similarity_score, item.incident_id))
        return matches[:limit]


class FakeStructuredTriageLLM:
    """LLM falso determinista compatible con .with_structured_output(schema)."""

    def __init__(
        self,
        payload: dict[str, Any] | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self._payload = payload or {}
        self._error = error
        self.calls: int = 0
        self.last_messages: list[Any] = []

    def with_structured_output(self, schema: Any) -> "FakeStructuredTriageLLM":
        self._schema = schema
        return self

    def invoke(self, messages: list[Any]) -> Any:
        self.calls += 1
        self.last_messages = messages
        if self._error is not None:
            raise self._error
        return self._schema.model_validate(self._payload)


def test_bdd_agentic_triage_paraphrased_checkout_outage() -> None:
    """Escenario 1 (Spec 005): Triaje agéntico de reporte parafraseado sin '502' ni 'urgente'."""
    # Given un clasificador agéntico operativo con LLM determinista y memoria semántica
    store = InMemoryCosineSemanticStore()
    fake_llm = FakeStructuredTriageLLM(
        payload={
            "severity": "P0",
            "component": "payments-gateway",
            "recommended_team": "Backend-Core",
            "duplicate_group_key": "payments-gateway:checkout-card-outage",
            "rationale": (
                "Interrupción total del flujo de cobros con tarjeta en checkout con impacto "
                "directo en ingresos aunque no se mencione HTTP 502 literalmente."
            ),
            "consistency_ratio": 0.96,
        }
    )
    agent = LangGraphTriageAgent(semantic_store=store, llm=fake_llm)
    assert isinstance(agent, TriageClassifierPort)
    assert isinstance(store, IncidentSemanticSearchPort)

    service = IncidentService(semantic_store=store, triage_classifier=agent)

    # When el operador solicita el triaje de un reporte parafraseado sin '502' ni 'urgente'
    result = service.triage_incident(
        incident_id="INC-5001",
        raw_text=(
            "Los clientes reportan que nadie puede finalizar compras con tarjeta "
            "en el checkout de la tienda web desde hace 12 minutos."
        ),
    )

    # Then clasifica correctamente como P0, payments-gateway, Backend-Core y langgraph_agent
    assert result.incident_id == "INC-5001"
    assert result.severity == "P0"
    assert result.component == "payments-gateway"
    assert result.recommended_team == "Backend-Core"
    assert result.duplicate_group_key == "payments-gateway:checkout-card-outage"
    assert result.strategy == "langgraph_agent"
    assert result.similar_incident_ids == ()
    assert fake_llm.calls == 1


def test_bdd_triage_enriched_with_similar_historical_incidents() -> None:
    """Escenario 2 (Spec 005): Enriquecimiento con incidentes históricos similares (máx. 3) y tolerancia a fallos del store."""
    # Given existen 4 incidentes históricos de pagos (incluyendo resueltos) en el índice semántico
    store = InMemoryCosineSemanticStore()
    store.index_incident(
        incident_id="INC-1001",
        title="Error 502 en pasarela de pagos",
        raw_text="Gateway de pagos devuelve 502 en cobros con tarjeta.",
        component="payments-gateway",
        status="RESOLVED",
    )
    store.index_incident(
        incident_id="INC-1006",
        title="Caída de pagos con tarjeta",
        raw_text="Fallo masivo en transacciones de cobros en pasarela de pagos.",
        component="payments-gateway",
        status="OPEN",
    )
    store.index_incident(
        incident_id="INC-2001",
        title="Checkout rechaza tarjetas",
        raw_text="Clientes sin poder completar compras con tarjeta en checkout.",
        component="payments-gateway",
        status="RESOLVED",
    )
    store.index_incident(
        incident_id="INC-2002",
        title="Error adicional de cobros",
        raw_text="Pasarela de pagos fallando en pagos con tarjeta.",
        component="payments-gateway",
        status="OPEN",
    )

    fake_llm = FakeStructuredTriageLLM(
        payload={
            "severity": "P0",
            "component": "payments-gateway",
            "recommended_team": "Backend-Core",
            "duplicate_group_key": "payments-gateway:http-502",
            "rationale": "Coincide con el historial de caídas críticas en payments-gateway.",
            "consistency_ratio": 0.98,
        }
    )
    agent = LangGraphTriageAgent(semantic_store=store, llm=fake_llm)

    # When se clasifica un nuevo reporte similar
    result = agent.classify(
        incident_id="INC-5002",
        raw_text="Los pagos con tarjeta en el checkout están fallando para todos los compradores.",
    )

    # Then consulta only_open=False, limit=3, min_similarity=0.45 y expone hasta 3 IDs coherentes
    assert len(store.search_calls) == 1
    assert store.search_calls[0]["only_open"] is False
    assert store.search_calls[0]["limit"] == 3
    assert store.search_calls[0]["min_similarity"] == pytest.approx(0.45)
    assert result.strategy == "langgraph_agent"
    assert len(result.similar_incident_ids) == 3
    assert set(result.similar_incident_ids).issubset(
        {"INC-1001", "INC-1006", "INC-2001", "INC-2002"}
    )

    # And si el índice semántico falla, el agente continúa clasificando sin abortar
    failing_store = InMemoryCosineSemanticStore(fail_on_search=True)
    resilient_agent = LangGraphTriageAgent(semantic_store=failing_store, llm=fake_llm)
    resilient_result = resilient_agent.classify(
        incident_id="INC-5003",
        raw_text="No pasan los pagos con tarjeta en checkout.",
    )
    assert resilient_result.strategy == "langgraph_agent"
    assert resilient_result.severity == "P0"
    assert resilient_result.similar_incident_ids == ()


def test_bdd_automatic_deterministic_fallback_on_llm_error_or_invalid_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Escenario 3 (Spec 005): Fallback automático ante error LLM, falta de GEMINI_API_KEY o salida inválida."""
    store = InMemoryCosineSemanticStore()
    report = "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en cobros."

    # Caso A: Error / timeout del proveedor LLM
    failing_llm = FakeStructuredTriageLLM(error=TimeoutError("Gemini timeout"))
    agent_timeout = LangGraphTriageAgent(semantic_store=store, llm=failing_llm)
    res_timeout = agent_timeout.classify("INC-5010", report)
    assert res_timeout.strategy == "heuristic_fallback"
    assert res_timeout.severity == "P0"
    assert res_timeout.component == "payments-gateway"
    assert res_timeout.recommended_team == "Backend-Core"
    assert res_timeout.similar_incident_ids == ()

    # Caso B: Ausencia de GEMINI_API_KEY
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    agent_no_key = LangGraphTriageAgent(semantic_store=store, llm=None, api_key="")
    res_no_key = agent_no_key.classify("INC-5011", report)
    assert res_no_key.strategy == "heuristic_fallback"
    assert res_no_key.severity == "P0"
    assert res_no_key.recommended_team == "Backend-Core"

    # Caso C: Salida con SeverityLevel fuera de catálogo ('P9')
    invalid_sev_llm = FakeStructuredTriageLLM(
        payload={
            "severity": "P9",
            "component": "payments-gateway",
            "recommended_team": "Backend-Core",
            "duplicate_group_key": "payments-gateway:http-502",
            "rationale": "Severidad inventada.",
        }
    )
    agent_bad_sev = LangGraphTriageAgent(semantic_store=store, llm=invalid_sev_llm)
    res_bad_sev = agent_bad_sev.classify("INC-5012", report)
    assert res_bad_sev.strategy == "heuristic_fallback"
    assert res_bad_sev.severity == "P0"

    # Caso D: Salida con TeamName fuera de catálogo ('Unknown-Squad')
    invalid_team_llm = FakeStructuredTriageLLM(
        payload={
            "severity": "P0",
            "component": "payments-gateway",
            "recommended_team": "Unknown-Squad",
            "duplicate_group_key": "payments-gateway:http-502",
            "rationale": "Equipo inventado.",
        }
    )
    agent_bad_team = LangGraphTriageAgent(semantic_store=store, llm=invalid_team_llm)
    res_bad_team = agent_bad_team.classify("INC-5013", report)
    assert res_bad_team.strategy == "heuristic_fallback"
    assert res_bad_team.recommended_team == "Backend-Core"


def test_bdd_reject_empty_inputs_before_agent_or_semantic_store(
    cli_runner: CliRunner,
) -> None:
    """Escenario 4 (Spec 005): Rechazo de entradas vacías/espacios antes de invocar al agente o al store."""
    store = InMemoryCosineSemanticStore()
    fake_llm = FakeStructuredTriageLLM(
        payload={
            "severity": "P0",
            "component": "payments-gateway",
            "recommended_team": "Backend-Core",
            "duplicate_group_key": "payments-gateway:http-502",
            "rationale": "No debería invocarse.",
        }
    )
    agent = LangGraphTriageAgent(semantic_store=store, llm=fake_llm)
    service = IncidentService(semantic_store=store, triage_classifier=agent)

    # REST -> 422
    client = TestClient(create_app(service=service))
    rest_resp = client.post(
        "/api/v1/incidents/triage",
        json={"incident_id": "   ", "raw_text": "   "},
    )
    assert rest_resp.status_code == 422

    # CLI -> exit code 1
    cli_module.configure_service(service)
    try:
        cli_res = cli_runner.invoke(
            cli_module.app,
            ["triage", "--incident-id", "INC-EMPTY", "--raw-text", "   "],
        )
        assert cli_res.exit_code == 1
    finally:
        cli_module.configure_service(None)

    # MCP -> ValueError controlado
    mcp_server.configure_service(service)
    try:
        with pytest.raises(ValueError, match="raw_text"):
            mcp_server.triage_incident(incident_id="INC-EMPTY", raw_text="   ")
    finally:
        mcp_server.configure_service(None)

    # Then ni el agente LLM ni el store semántico fueron invocados
    assert fake_llm.calls == 0
    assert len(store.search_calls) == 0


def test_bdd_multi_adapter_parity_rest_cli_mcp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cli_runner: CliRunner,
) -> None:
    """Escenario 5 (Spec 005): Paridad multi-adaptador (REST, CLI y MCP) exponiendo strategy y similar_incident_ids."""
    # Given servicio compartido con repositorio SQLite aislado, memoria semántica y agente determinista
    repo = SQLiteIncidentRepository(db_path=str(tmp_path / "spec_005_parity.db"))
    store = InMemoryCosineSemanticStore()
    store.index_incident(
        incident_id="INC-HIST-01",
        title="Caída 502 en pagos",
        raw_text="Gateway de pagos devuelve 502 en cobros con tarjeta.",
        component="payments-gateway",
        status="RESOLVED",
    )
    fake_llm = FakeStructuredTriageLLM(
        payload={
            "severity": "P0",
            "component": "payments-gateway",
            "recommended_team": "Backend-Core",
            "duplicate_group_key": "payments-gateway:checkout-outage",
            "rationale": "Caída total de cobros con tarjeta alineada con INC-HIST-01.",
            "consistency_ratio": 0.95,
        }
    )
    agent = LangGraphTriageAgent(semantic_store=store, llm=fake_llm)
    service = IncidentService(
        repository=repo,
        semantic_store=store,
        triage_classifier=agent,
    )

    raw_text = "Los clientes no pueden finalizar sus compras con tarjeta en checkout."

    # When se invoca REST POST /api/v1/incidents/triage
    client = TestClient(create_app(service=service))
    rest_triage = client.post(
        "/api/v1/incidents/triage",
        json={"incident_id": "INC-5100", "raw_text": raw_text},
    )
    assert rest_triage.status_code == 200
    rest_data = rest_triage.json()

    # And se invoca CLI triage
    cli_module.configure_service(service)
    try:
        cli_res = cli_runner.invoke(
            cli_module.app,
            ["triage", "--incident-id", "INC-5100", "--raw-text", raw_text],
        )
        assert cli_res.exit_code == 0
        cli_data = json.loads(cli_res.stdout)
    finally:
        cli_module.configure_service(None)

    # And se invocan las herramientas MCP triage_incident y create_incident
    mcp_server.configure_service(service)
    try:
        mcp_triage = mcp_server.triage_incident(
            incident_id="INC-5100",
            raw_text=raw_text,
        )
        mcp_created = mcp_server.create_incident(
            incident_id="INC-5101",
            title="Fallo de compras en checkout",
            raw_text=raw_text,
        )
    finally:
        mcp_server.configure_service(None)

    # Then REST, CLI y MCP triage producen resultados idénticos con strategy y similar_incident_ids
    assert rest_data == cli_data == mcp_triage
    assert rest_data["severity"] == "P0"
    assert rest_data["component"] == "payments-gateway"
    assert rest_data["recommended_team"] == "Backend-Core"
    assert rest_data["strategy"] == "langgraph_agent"
    assert rest_data["similar_incident_ids"] == ["INC-HIST-01"]

    # And MCP create_incident expone triage_strategy y similar_incident_ids junto a la persistencia
    assert mcp_created["incident_id"] == "INC-5101"
    assert mcp_created["severity"] == "P0"
    assert mcp_created["component"] == "payments-gateway"
    assert mcp_created["triage_strategy"] == "langgraph_agent"
    assert mcp_created["similar_incident_ids"] == ["INC-HIST-01"]

    # And factory.create_incident_service selecciona LangGraphTriageAgent con clave y RuleBased sin clave
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'factory_test.db'}")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    svc_no_key = create_incident_service()
    assert isinstance(svc_no_key._triage_classifier, RuleBasedTriageClassifier)

    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")
    svc_with_key = create_incident_service()
    assert isinstance(svc_with_key._triage_classifier, LangGraphTriageAgent)

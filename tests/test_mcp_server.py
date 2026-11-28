"""Pruebas unitarias iniciales del adaptador primario MCP de IncidentOps."""

from datetime import datetime
import pytest

from src.adapters.inbound import mcp_server
from src.adapters.outbound.factory import create_incident_service
from src.application.services import IncidentNotFoundError, IncidentService


@pytest.fixture(autouse=True)
def isolated_mcp_service():
    """Inyecta un IncidentService con SQLite en memoria aislado para cada prueba."""
    service = create_incident_service("sqlite:///:memory:")
    mcp_server.configure_service(service)
    yield service
    mcp_server.configure_service(None)


def test_mcp_triage_incident_returns_clean_json_without_stdout(capsys):
    """El triaje vía MCP retorna dict JSON limpio sin escribir nada en stdout."""
    result = mcp_server.triage_incident(
        incident_id="INC-MCP-001",
        raw_text="El gateway de pagos devuelve HTTP 502 de forma masiva",
    )

    captured = capsys.readouterr()
    assert captured.out == ""
    assert result["incident_id"] == "INC-MCP-001"
    assert result["severity"] in {"P0", "P1", "P2", "P3"}
    assert isinstance(result["component"], str) and result["component"]
    assert isinstance(result["recommended_team"], str) and result["recommended_team"]
    assert isinstance(result["duplicate_group_key"], str) and ":" in result["duplicate_group_key"]
    assert isinstance(result["consistency_ratio"], float)


def test_mcp_create_incident_persists_and_detects_duplicates(capsys):
    """Crear dos incidentes equivalentes persiste ambos y detecta el duplicado."""
    first = mcp_server.create_incident(
        title="Error 502 en pagos",
        raw_text="El gateway de pagos devuelve HTTP 502 en checkout",
        incident_id="INC-MCP-101",
        created_at="2026-11-28T10:00:00",
    )
    second = mcp_server.create_incident(
        title="Falla repetida en pagos",
        raw_text="El gateway de pagos devuelve HTTP 502 para tarjetas",
        incident_id="INC-MCP-102",
        created_at="2026-11-28T10:05:00",
    )

    captured = capsys.readouterr()
    assert captured.out == ""
    assert first["incident_id"] == "INC-MCP-101"
    assert first["status"] == "OPEN"
    assert first["created_at"] == "2026-11-28T10:00:00"
    assert first["is_duplicate"] is False
    assert first["duplicate_of"] == []

    assert second["incident_id"] == "INC-MCP-102"
    assert second["is_duplicate"] is True
    assert "INC-MCP-101" in second["duplicate_of"]


def test_mcp_get_active_incidents_summary_and_component_filter(capsys):
    """El resumen de incidentes activos soporta filtro por componente y reference_time."""
    created_payments = mcp_server.create_incident(
        title="Caída de pagos",
        raw_text="El gateway de pagos devuelve HTTP 502 en producción",
        incident_id="INC-MCP-201",
        created_at="2026-11-28T10:00:00",
    )
    mcp_server.create_incident(
        title="Latencia en login",
        raw_text="El servicio de autenticación presenta lentitud intermitente",
        incident_id="INC-MCP-202",
        created_at="2026-11-28T10:00:00",
    )

    full_summary = mcp_server.get_active_incidents_summary(
        reference_time="2026-11-28T10:30:00",
    )
    filtered_summary = mcp_server.get_active_incidents_summary(
        component=created_payments["component"],
        reference_time="2026-11-28T10:30:00",
    )

    captured = capsys.readouterr()
    assert captured.out == ""
    assert full_summary["total_active"] == 2
    assert len(full_summary["incidents"]) == 2
    assert filtered_summary["total_active"] >= 1
    assert all(
        item["component"] == created_payments["component"]
        for item in filtered_summary["incidents"]
    )


def test_mcp_evaluate_incident_sla_and_not_found(capsys):
    """Evalúa SLA determinista para incidente existente y lanza IncidentNotFoundError (404)."""
    mcp_server.create_incident(
        title="Error crítico en pagos",
        raw_text="El gateway de pagos devuelve HTTP 502 de forma total",
        incident_id="INC-MCP-301",
        created_at="2026-11-28T10:00:00",
    )

    sla = mcp_server.evaluate_incident_sla(
        incident_id="INC-MCP-301",
        reference_time="2026-11-28T10:50:00",
    )

    captured = capsys.readouterr()
    assert captured.out == ""
    assert sla["incident_id"] == "INC-MCP-301"
    assert sla["elapsed_minutes"] == 50
    assert isinstance(sla["allowed_minutes"], int)
    assert isinstance(sla["is_breached"], bool)
    assert isinstance(sla["requires_escalation"], bool)

    with pytest.raises(IncidentNotFoundError):
        mcp_server.evaluate_incident_sla(incident_id="INC-NO-EXISTE")


def test_mcp_check_health_connected_and_unavailable(capsys):
    """check_health retorna connected con BD sana y unavailable ante fallo."""
    healthy = mcp_server.check_health()
    assert healthy == {"status": "ok", "database": "connected"}

    mcp_server.configure_service(IncidentService(repository=None))
    unhealthy = mcp_server.check_health()
    assert unhealthy == {"status": "error", "database": "unavailable"}

    captured = capsys.readouterr()
    assert captured.out == ""


def test_mcp_validation_errors():
    """Valida errores claros ante entradas vacías o fechas ISO 8601 malformadas."""
    with pytest.raises(ValueError, match="incident_id"):
        mcp_server.triage_incident(incident_id="   ", raw_text="Error 500")

    with pytest.raises(ValueError, match="ISO 8601"):
        mcp_server.create_incident(
            title="Error",
            raw_text="Fallo de servicio",
            created_at="fecha-invalida",
        )

    with pytest.raises(ValueError, match="ISO 8601"):
        mcp_server.get_active_incidents_summary(reference_time="no-es-fecha")

    # Verifica que created_at válido sin incident_id autogenera ID e ISO string parseable
    auto = mcp_server.create_incident(
        title="Error autogenerado",
        raw_text="Fallo de base de datos timeout",
    )
    assert auto["incident_id"].startswith("INC-")
    assert isinstance(datetime.fromisoformat(auto["created_at"]), datetime)


def test_mcp_tools_have_verbose_docstrings():
    """Todas las herramientas @mcp.tool() deben tener docstrings completos y detallados."""
    tools = [
        mcp_server.triage_incident,
        mcp_server.create_incident,
        mcp_server.get_active_incidents_summary,
        mcp_server.evaluate_incident_sla,
        mcp_server.search_similar_incidents,
        mcp_server.check_health,
    ]
    for fn in tools:
        doc = fn.__doc__ or ""
        lines = [line.strip() for line in doc.splitlines() if line.strip()]
        assert len(lines) >= 10, f"Docstring demasiado corto en {fn.__name__}"
        assert "Args:" in doc, f"Falta sección Args en {fn.__name__}"
        assert "Returns:" in doc, f"Falta sección Returns en {fn.__name__}"
        assert "Raises:" in doc, f"Falta sección Raises en {fn.__name__}"


def test_mcp_search_similar_incidents_and_service_wiring(capsys, monkeypatch):
    """Valida search_similar_incidents vía MCP, validaciones, resiliencia de indexado y fábrica."""
    from src.adapters.outbound.factory import create_repository
    from src.adapters.outbound.langgraph_duplicate_detector import (
        HeuristicDuplicateDetector,
        LangGraphDuplicateDetector,
    )
    from src.domain.models import DuplicateDetectionResult, SimilarIncidentMatch

    # Sin semantic_store (SQLite por defecto) -> RuntimeError y validaciones
    with pytest.raises(ValueError, match="query"):
        mcp_server.search_similar_incidents(query="   ")
    with pytest.raises(ValueError, match="limit"):
        mcp_server.search_similar_incidents(query="pagos", limit=0)
    with pytest.raises(RuntimeError, match="búsqueda semántica"):
        mcp_server.search_similar_incidents(query="pagos")

    # Con semantic_store y duplicate_detector inyectados (incluyendo fallo de indexación)
    class FailingIndexStore:
        def index_incident(self, incident_id, title, raw_text, component, status) -> None:
            raise RuntimeError("Cuota excedida en Gemini Embeddings")

        def search_similar(
            self, query_text, limit=5, only_open=True, exclude_incident_id=None, min_similarity=0.45
        ):
            return [
                SimilarIncidentMatch(
                    incident_id="INC-1001",
                    title="Error 502 en pagos",
                    component="payments-gateway",
                    status="OPEN",
                    similarity_score=0.91,
                    snippet="HTTP 502 en tarjeta",
                )
            ]

    class StubDetector:
        def detect_open_duplicates(self, incident_id, title, raw_text, duplicate_group_key):
            return DuplicateDetectionResult(
                is_duplicate=True,
                duplicate_of=["INC-1001"],
                strategy="langgraph_semantic",
                rationale="Mismo fallo de checkout.",
                candidate_ids=["INC-1001"],
            )

    repo = create_repository("sqlite:///:memory:")
    mcp_server.configure_service(
        IncidentService(
            repository=repo,
            semantic_store=FailingIndexStore(),
            duplicate_detector=StubDetector(),
        )
    )

    created = mcp_server.create_incident(
        title="Fallo en checkout",
        raw_text="No pueden pagar con tarjeta",
        incident_id="INC-3102",
    )
    assert created["is_duplicate"] is True
    assert created["duplicate_of"] == ["INC-1001"]
    assert repo.get_incident("INC-3102") is not None

    matches = mcp_server.search_similar_incidents(query="error tarjeta checkout", limit=3)
    assert len(matches) == 1
    assert matches[0]["incident_id"] == "INC-1001"
    assert matches[0]["similarity_score"] == pytest.approx(0.91)

    captured = capsys.readouterr()
    assert captured.out == ""

    # Fábrica: SQLite -> HeuristicDuplicateDetector; Postgres + GEMINI_API_KEY -> LangGraphDuplicateDetector
    sqlite_service = create_incident_service("sqlite:///:memory:")
    assert isinstance(sqlite_service._duplicate_detector, HeuristicDuplicateDetector)

    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-key-12345")
    pg_service = create_incident_service(
        "postgresql://incidentops:incidentops@localhost:5432/incidentops"
    )
    assert isinstance(pg_service._duplicate_detector, LangGraphDuplicateDetector)
    assert pg_service._semantic_store is not None

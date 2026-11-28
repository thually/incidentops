"""Pruebas 100% offline de Semana 3: MCP + LangGraphDuplicateDetector + similitud coseno en memoria."""

from dataclasses import dataclass
import math
from typing import Any

from src.adapters.inbound import mcp_server
from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.langgraph_duplicate_detector import LangGraphDuplicateDetector
from src.application.ports import IncidentSemanticSearchPort
from src.application.services import IncidentService
from src.domain.models import IncidentStatus, SimilarIncidentMatch


def _embed_concepts(text: str) -> list[float]:
    """Vectorizador determinista en Python puro para pruebas de similitud coseno offline."""
    lowered = text.lower()
    groups = [
        ("pago", "pagos", "tarjeta", "checkout", "compra", "compras", "cobro", "cobros", "502", "pasarela"),
        ("redis", "cache", "caché", "memoria", "eviction", "autenticación", "clave", "acl"),
        ("postgres", "postgresql", "base de datos", "pool", "conexiones", "sql"),
        ("certificado", "tls", "ssl", "staging", "rotación"),
        ("botón", "csv", "color", "verde", "ui"),
    ]
    vec = [
        float(sum(1 for kw in group if kw in lowered))
        for group in groups
    ]
    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0.0:
        return [0.0] * len(groups)
    return [v / norm for v in vec]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


@dataclass
class _StoredVectorRecord:
    incident_id: str
    title: str
    raw_text: str
    component: str
    status: IncidentStatus
    vector: list[float]


class InMemoryCosineSemanticStore:
    """Doble en memoria de IncidentSemanticSearchPort con similitud coseno real en Python."""

    OPEN_STATUSES = frozenset({"OPEN", "IN_PROGRESS", "ESCALATION_REQUIRED"})

    def __init__(self) -> None:
        self._records: dict[str, _StoredVectorRecord] = {}

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        vec = _embed_concepts(f"{title}\n{raw_text}")
        self._records[incident_id] = _StoredVectorRecord(
            incident_id=incident_id,
            title=title,
            raw_text=raw_text,
            component=component,
            status=status,
            vector=vec,
        )

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        q_vec = _embed_concepts(query_text)
        scored: list[SimilarIncidentMatch] = []
        for rec in self._records.values():
            if only_open and rec.status not in self.OPEN_STATUSES:
                continue
            if exclude_incident_id and rec.incident_id == exclude_incident_id:
                continue
            score = _cosine_similarity(q_vec, rec.vector)
            if score >= min_similarity:
                scored.append(
                    SimilarIncidentMatch(
                        incident_id=rec.incident_id,
                        title=rec.title,
                        component=rec.component,
                        status=rec.status,
                        similarity_score=score,
                        snippet=rec.raw_text[:200],
                    )
                )
        scored.sort(key=lambda item: item.similarity_score, reverse=True)
        return scored[:limit]


class DeterministicFakeRunnable:
    """Simula llm.with_structured_output(...) con lógica determinista sin red."""

    def __init__(self, decision_fn=None, error: Exception | None = None) -> None:
        self._decision_fn = decision_fn
        self._error = error
        self.call_count = 0

    def invoke(self, messages: Any) -> dict[str, Any]:
        self.call_count += 1
        if self._error is not None:
            raise self._error
        return self._decision_fn(messages)


class DeterministicFakeLLM:
    """Doble de ChatGoogleGenerativeAI para pruebas 100% offline."""

    def __init__(self, runnable: DeterministicFakeRunnable) -> None:
        self._runnable = runnable

    def with_structured_output(self, schema: Any) -> DeterministicFakeRunnable:
        del schema
        return self._runnable


def test_offline_paraphrased_duplicate_inc3101_vs_inc3102():
    """Detecta positivamente el duplicado parafraseado INC-3101 vs INC-3102 sin red."""
    repo = create_repository("sqlite:///:memory:")
    store = InMemoryCosineSemanticStore()
    assert isinstance(store, IncidentSemanticSearchPort)

    runnable = DeterministicFakeRunnable(
        decision_fn=lambda _msgs: {
            "is_duplicate": True,
            "duplicate_of": ["INC-3101"],
            "rationale": "Ambos reportes describen fallos al pagar con tarjeta en el checkout.",
        }
    )
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        repository=repo,
        llm=DeterministicFakeLLM(runnable),
    )
    service = IncidentService(
        repository=repo,
        semantic_store=store,
        duplicate_detector=detector,
    )

    first = service.create_incident(
        incident_id="INC-3101",
        title="Error 502 en pasarela de pagos",
        raw_text="URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en cobros con tarjeta.",
    )
    assert first.is_duplicate is False
    assert first.duplicate_of == []
    assert runnable.call_count == 0  # Cortocircuito al estar vacío el índice

    second = service.create_incident(
        incident_id="INC-3102",
        title="Fallo al finalizar compra en checkout",
        raw_text="Los clientes reportan que no pueden completar compras con tarjeta en la tienda web desde hace 10 minutos.",
    )
    assert second.is_duplicate is True
    assert second.duplicate_of == ["INC-3101"]
    assert runnable.call_count == 1


def test_offline_rejects_semantic_false_positive_same_redis_component():
    """Rechaza un falso positivo semántico entre dos incidentes distintos de Redis."""
    repo = create_repository("sqlite:///:memory:")
    store = InMemoryCosineSemanticStore()

    # El store devuelve alta similitud coseno por compartir vocabulario Redis,
    # pero el nodo LLM verifica que son causas raíz distintas (OOM/eviction vs ACL/auth).
    runnable = DeterministicFakeRunnable(
        decision_fn=lambda _msgs: {
            "is_duplicate": False,
            "duplicate_of": [],
            "rationale": (
                "Falso positivo descartado: ambos mencionan Redis, pero uno es "
                "saturación de memoria/eviction y el otro es rechazo de autenticación ACL."
            ),
        }
    )
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        repository=repo,
        llm=DeterministicFakeLLM(runnable),
    )

    store.index_incident(
        incident_id="INC-REDIS-01",
        title="Redis alcanzando límite de memoria y eviction masivo",
        raw_text="El clúster Redis de caché reporta uso de memoria al 99% con eviction de llaves.",
        component="cache-redis",
        status="OPEN",
    )

    result = detector.detect_open_duplicates(
        incident_id="INC-REDIS-02",
        title="Fallo de autenticación ACL en Redis",
        raw_text="Servicios backend reciben error de autenticación y clave inválida contra Redis caché.",
        duplicate_group_key="cache-redis:acl-auth-error",
    )
    assert result.candidate_ids == ["INC-REDIS-01"]
    assert result.is_duplicate is False
    assert result.duplicate_of == []
    assert result.strategy == "langgraph_semantic"
    assert runnable.call_count == 1


def test_offline_short_circuit_without_llm_and_fallback_on_llm_error():
    """Valida cortocircuito sin LLM sin candidatos y fallback heurístico ante fallo del LLM."""
    repo = create_repository("sqlite:///:memory:")
    store = InMemoryCosineSemanticStore()

    # 1. Cortocircuito sin LLM cuando no hay candidatos similares
    idle_runnable = DeterministicFakeRunnable(
        decision_fn=lambda _msgs: {"is_duplicate": True, "duplicate_of": [], "rationale": ""}
    )
    detector_sc = LangGraphDuplicateDetector(
        semantic_store=store,
        repository=repo,
        llm=DeterministicFakeLLM(idle_runnable),
    )
    store.index_incident(
        incident_id="INC-CERT-01",
        title="Rotación de certificado TLS en staging",
        raw_text="El certificado TLS de staging vence en 14 días.",
        component="infra-certificates",
        status="OPEN",
    )
    sc_result = detector_sc.detect_open_duplicates(
        incident_id="INC-UI-01",
        title="Cambiar color de botón CSV",
        raw_text="Cambiar color del botón exportar CSV a verde.",
        duplicate_group_key="frontend-ui:ui-enhancement",
    )
    assert sc_result.is_duplicate is False
    assert sc_result.strategy == "semantic_short_circuit"
    assert idle_runnable.call_count == 0

    # 2. Fallback automático a heurística cuando falla el LLM
    failing_runnable = DeterministicFakeRunnable(error=RuntimeError("Gemini 503 unavailable"))
    detector_fb = LangGraphDuplicateDetector(
        semantic_store=store,
        repository=repo,
        llm=DeterministicFakeLLM(failing_runnable),
    )
    service = IncidentService(
        repository=repo,
        semantic_store=store,
        duplicate_detector=detector_fb,
    )
    service.create_incident(
        incident_id="INC-PAY-01",
        title="Error 502 en pagos",
        raw_text="El gateway de pagos devuelve HTTP 502 en transacciones con tarjeta.",
    )
    fb_creation = service.create_incident(
        incident_id="INC-PAY-02",
        title="Caída 502 en pasarela de pagos",
        raw_text="Otra vez error 502 en pagos con tarjeta.",
    )
    assert failing_runnable.call_count == 1
    assert fb_creation.is_duplicate is True
    assert fb_creation.duplicate_of == ["INC-PAY-01"]


def test_offline_mcp_tools_create_incident_and_search_similar(capsys):
    """Invoca directamente create_incident y search_similar_incidents de mcp_server offline."""
    repo = create_repository("sqlite:///:memory:")
    store = InMemoryCosineSemanticStore()
    runnable = DeterministicFakeRunnable(
        decision_fn=lambda _msgs: {
            "is_duplicate": True,
            "duplicate_of": ["INC-3101"],
            "rationale": "Duplicado semántico de cobros con tarjeta.",
        }
    )
    detector = LangGraphDuplicateDetector(
        semantic_store=store,
        repository=repo,
        llm=DeterministicFakeLLM(runnable),
    )
    service = IncidentService(
        repository=repo,
        semantic_store=store,
        duplicate_detector=detector,
    )

    mcp_server.configure_service(service)
    try:
        res1 = mcp_server.create_incident(
            incident_id="INC-3101",
            title="Error 502 en pasarela de pagos",
            raw_text="URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en cobros con tarjeta.",
        )
        res2 = mcp_server.create_incident(
            incident_id="INC-3102",
            title="Fallo al finalizar compra en checkout",
            raw_text="Los clientes no pueden completar compras con tarjeta en la tienda web.",
        )
        matches = mcp_server.search_similar_incidents(
            query="problemas al cobrar tarjeta en checkout",
            limit=5,
            only_open=True,
        )
    finally:
        mcp_server.configure_service(None)

    captured = capsys.readouterr()
    assert captured.out == ""
    assert res1["is_duplicate"] is False
    assert res2["is_duplicate"] is True
    assert res2["duplicate_of"] == ["INC-3101"]
    assert len(matches) == 2
    assert {m["incident_id"] for m in matches} == {"INC-3101", "INC-3102"}
    assert all(m["similarity_score"] >= 0.45 for m in matches)

"""Pruebas de contratos hexagonales y PgVectorIncidentSemanticStore."""

import math
import os

import psycopg
import pytest

from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.application.ports import DuplicateDetectorPort, IncidentSemanticSearchPort
from src.domain.models import DuplicateDetectionResult, SimilarIncidentMatch


class FakeDeterministicEmbeddings:
    """Proveedor determinista de embeddings de 768 dimensiones para pruebas."""

    DIMENSIONS = 768

    def embed_query(self, text: str) -> list[float]:
        lowered = text.lower()
        vec = [0.0] * self.DIMENSIONS
        if any(word in lowered for word in ("pago", "tarjeta", "checkout", "502", "cobro")):
            vec[0] = 1.0
            vec[1] = 0.2
        elif any(word in lowered for word in ("postgres", "pool", "base de datos", "sql")):
            vec[2] = 1.0
        else:
            vec[3] = 1.0

        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


def test_domain_models_and_protocols_are_runtime_checkable():
    """Los modelos puros y protocolos cumplen las firmas hexagonales esperadas."""
    match = SimilarIncidentMatch(
        incident_id="INC-1001",
        title="Caída en pagos",
        component="payments-gateway",
        status="OPEN",
        similarity_score=0.92,
        snippet="HTTP 502 en pagos",
    )
    assert match.similarity_score == pytest.approx(0.92)

    dup = DuplicateDetectionResult(
        is_duplicate=True,
        duplicate_of=["INC-1001"],
        strategy="semantic-langgraph",
        rationale="Mismo incidente de cobros con tarjeta.",
        candidate_ids=["INC-1001"],
    )
    assert dup.is_duplicate is True

    store = PgVectorIncidentSemanticStore(
        dsn="postgresql://incidentops:incidentops@localhost:5432/incidentops",
        embeddings_provider=FakeDeterministicEmbeddings(),
    )
    assert isinstance(store, IncidentSemanticSearchPort)

    class DummyDetector:
        def detect_open_duplicates(
            self,
            incident_id: str,
            title: str,
            raw_text: str,
            duplicate_group_key: str,
        ) -> DuplicateDetectionResult:
            return dup

    assert isinstance(DummyDetector(), DuplicateDetectorPort)


def test_pgvector_semantic_store_index_and_search_integration():
    """Valida index_incident y search_similar contra PostgreSQL + pgvector local."""
    dsn = os.getenv(
        "DATABASE_URL",
        "postgresql://incidentops:incidentops@localhost:5432/incidentops",
    )
    if not dsn.startswith(("postgresql://", "postgres://")):
        pytest.skip("DATABASE_URL no apunta a PostgreSQL.")

    try:
        with psycopg.connect(dsn, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
    except psycopg.Error:
        pytest.skip("Contenedor PostgreSQL + pgvector no accesible en localhost:5432.")

    store = PgVectorIncidentSemanticStore(
        dsn=dsn,
        embeddings_provider=FakeDeterministicEmbeddings(),
    )

    test_ids = ("TEST-PGV-001", "TEST-PGV-002", "TEST-PGV-003")
    try:
        store.index_incident(
            incident_id="TEST-PGV-001",
            title="Error 502 en pasarela de pagos",
            raw_text="El gateway de pagos devuelve HTTP 502 en cobros con tarjeta.",
            component="payments-gateway",
            status="OPEN",
        )
        store.index_incident(
            incident_id="TEST-PGV-002",
            title="Incidente resuelto de pagos",
            raw_text="Error previo en cobros con tarjeta ya mitigado.",
            component="payments-gateway",
            status="RESOLVED",
        )
        store.index_incident(
            incident_id="TEST-PGV-003",
            title="Saturación de PostgreSQL",
            raw_text="El pool de conexiones de postgres está al 95%.",
            component="database-cluster",
            status="OPEN",
        )

        matches = store.search_similar(
            query_text="Clientes no pueden finalizar compra con tarjeta en checkout",
            limit=5,
            only_open=True,
            exclude_incident_id="TEST-PGV-999",
            min_similarity=0.80,
        )
        assert any(m.incident_id == "TEST-PGV-001" for m in matches)
        assert all(m.incident_id != "TEST-PGV-002" for m in matches)
        assert all(m.incident_id != "TEST-PGV-003" for m in matches)

        excluded = store.search_similar(
            query_text="Clientes no pueden finalizar compra con tarjeta en checkout",
            limit=5,
            only_open=True,
            exclude_incident_id="TEST-PGV-001",
            min_similarity=0.80,
        )
        assert all(m.incident_id != "TEST-PGV-001" for m in excluded)
    finally:
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM incident_embeddings WHERE incident_id = ANY(%s)",
                    (list(test_ids),),
                )
            conn.commit()

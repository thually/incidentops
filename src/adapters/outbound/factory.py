"""Fábrica de adaptadores secundarios configurada vía DATABASE_URL."""

import os
from pathlib import Path
from typing import Optional

from src.adapters.outbound.langgraph_duplicate_detector import (
    HeuristicDuplicateDetector,
    LangGraphDuplicateDetector,
)
from src.adapters.outbound.langgraph_triage_agent import (
    LangGraphTriageAgent,
    RuleBasedTriageClassifier,
)
from src.adapters.outbound.observability import configure_mlflow_tracing
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.adapters.outbound.postgres_repository import PostgresIncidentRepository
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import (
    IncidentRepositoryPort,
    IncidentSemanticSearchPort,
    TriageClassifierPort,
)
from src.application.services import IncidentService

_PLACEHOLDER_GEMINI_KEYS = frozenset({"", "tu_api_key_de_google_ai_studio"})


def _has_valid_gemini_api_key() -> bool:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    return api_key not in _PLACEHOLDER_GEMINI_KEYS


def create_repository(
    database_url: Optional[str] = None,
) -> IncidentRepositoryPort:
    """Instancia el repositorio de incidentes (SQLite o PostgreSQL) según DATABASE_URL."""
    url = database_url or os.getenv("DATABASE_URL", "sqlite:///:memory:")

    if url.startswith("postgresql://") or url.startswith("postgres://"):
        return PostgresIncidentRepository(database_url=url)

    if url == "sqlite:///:memory:":
        return SQLiteIncidentRepository(db_path=":memory:")

    if url.startswith("sqlite:///"):
        db_file = url[len("sqlite:///") :]
        if db_file and db_file != ":memory:":
            Path(db_file).parent.mkdir(parents=True, exist_ok=True)
        return SQLiteIncidentRepository(db_path=db_file or ":memory:")

    raise ValueError(f"Esquema DATABASE_URL no soportado actualmente: {url}")


def create_incident_service(
    database_url: Optional[str] = None,
) -> IncidentService:
    """Construye IncidentService conectando pgvector y agentes LangGraph según el entorno."""
    configure_mlflow_tracing()
    url = database_url or os.getenv("DATABASE_URL", "sqlite:///:memory:")
    repository = create_repository(database_url=url)

    is_postgres = url.startswith("postgresql://") or url.startswith("postgres://")
    has_gemini_key = _has_valid_gemini_api_key()

    semantic_store: Optional[IncidentSemanticSearchPort] = (
        PgVectorIncidentSemanticStore(dsn=url)
        if is_postgres and has_gemini_key
        else None
    )
    duplicate_detector = (
        LangGraphDuplicateDetector(
            semantic_store=semantic_store,
            repository=repository,
        )
        if semantic_store is not None
        else HeuristicDuplicateDetector(repository=repository)
    )
    triage_classifier: TriageClassifierPort = (
        LangGraphTriageAgent(semantic_store=semantic_store)
        if has_gemini_key
        else RuleBasedTriageClassifier(strategy="heuristic_fallback")
    )

    return IncidentService(
        repository=repository,
        semantic_store=semantic_store,
        duplicate_detector=duplicate_detector,
        triage_classifier=triage_classifier,
    )


get_incident_repository = create_repository

"""Adaptador secundario de búsqueda semántica sobre PostgreSQL + pgvector."""

import os
from typing import Any, Dict

from langchain_google_genai import GoogleGenerativeAIEmbeddings
from pgvector import Vector
from pgvector.psycopg import register_vector
import psycopg
from psycopg.rows import dict_row

from src.domain.models import IncidentStatus, SimilarIncidentMatch


_SQL_SEARCH_ALL = """
    SELECT
        incident_id,
        title,
        raw_text,
        component,
        status,
        1 - (embedding <=> %s::vector) AS similarity_score
    FROM incident_embeddings
    WHERE 1 - (embedding <=> %s::vector) >= %s
    ORDER BY embedding <=> %s::vector ASC
    LIMIT %s
"""

_SQL_SEARCH_ALL_EXCLUDE = """
    SELECT
        incident_id,
        title,
        raw_text,
        component,
        status,
        1 - (embedding <=> %s::vector) AS similarity_score
    FROM incident_embeddings
    WHERE 1 - (embedding <=> %s::vector) >= %s
      AND incident_id <> %s
    ORDER BY embedding <=> %s::vector ASC
    LIMIT %s
"""

_SQL_SEARCH_OPEN = """
    SELECT
        incident_id,
        title,
        raw_text,
        component,
        status,
        1 - (embedding <=> %s::vector) AS similarity_score
    FROM incident_embeddings
    WHERE 1 - (embedding <=> %s::vector) >= %s
      AND status IN ('OPEN', 'IN_PROGRESS', 'ESCALATION_REQUIRED')
    ORDER BY embedding <=> %s::vector ASC
    LIMIT %s
"""

_SQL_SEARCH_OPEN_EXCLUDE = """
    SELECT
        incident_id,
        title,
        raw_text,
        component,
        status,
        1 - (embedding <=> %s::vector) AS similarity_score
    FROM incident_embeddings
    WHERE 1 - (embedding <=> %s::vector) >= %s
      AND status IN ('OPEN', 'IN_PROGRESS', 'ESCALATION_REQUIRED')
      AND incident_id <> %s
    ORDER BY embedding <=> %s::vector ASC
    LIMIT %s
"""


class PgVectorIncidentSemanticStore:
    """Implementa IncidentSemanticSearchPort usando pgvector y gemini-embedding-001."""

    VECTOR_DIMENSIONS = 768
    DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
    SNIPPET_MAX_LEN = 200

    def __init__(
        self,
        dsn: str,
        embeddings_provider: Any | None = None,
        embedding_model: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self.dsn = dsn
        self._embeddings_provider = embeddings_provider
        self._embedding_model = (
            embedding_model
            or os.getenv("GEMINI_EMBEDDING_MODEL", self.DEFAULT_EMBEDDING_MODEL)
        )
        self._api_key = api_key or os.getenv("GEMINI_API_KEY")
        self._schema_initialized = False

    def _get_embeddings_provider(self) -> Any:
        if self._embeddings_provider is None:
            self._embeddings_provider = GoogleGenerativeAIEmbeddings(
                model=self._embedding_model,
                google_api_key=self._api_key,
                output_dimensionality=self.VECTOR_DIMENSIONS,
            )
        return self._embeddings_provider

    def _embed_text(self, text: str) -> list[float]:
        provider = self._get_embeddings_provider()
        if hasattr(provider, "embed_query"):
            vector = provider.embed_query(text)
        elif hasattr(provider, "embed_documents"):
            vector = provider.embed_documents([text])[0]
        else:
            raise TypeError(
                "El proveedor de embeddings debe implementar 'embed_query' o 'embed_documents'."
            )

        values = [float(x) for x in vector]
        if len(values) != self.VECTOR_DIMENSIONS:
            raise ValueError(
                f"Dimensión de embedding inválida: se esperaban {self.VECTOR_DIMENSIONS} "
                f"dimensiones y se recibieron {len(values)}."
            )
        return values

    def _connect(self) -> psycopg.Connection[Dict[str, Any]]:
        conn = psycopg.connect(self.dsn, row_factory=dict_row)
        if self._schema_initialized:
            register_vector(conn)
        return conn

    def _ensure_schema(self, conn: psycopg.Connection[Dict[str, Any]]) -> None:
        if self._schema_initialized:
            return
        with conn.cursor() as cursor:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")
        # Confirmar CREATE EXTENSION antes de registrar el tipo vector en psycopg.
        conn.commit()
        register_vector(conn)

        with conn.cursor() as cursor:
            cursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS incident_embeddings (
                    incident_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    raw_text TEXT NOT NULL,
                    component TEXT NOT NULL,
                    status TEXT NOT NULL,
                    embedding vector({self.VECTOR_DIMENSIONS}) NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_incident_embeddings_hnsw
                ON incident_embeddings
                USING hnsw (embedding vector_cosine_ops)
                """
            )
        conn.commit()
        self._schema_initialized = True

    @classmethod
    def _build_snippet(cls, raw_text: str) -> str:
        clean = " ".join(raw_text.split())
        if len(clean) <= cls.SNIPPET_MAX_LEN:
            return clean
        return f"{clean[: cls.SNIPPET_MAX_LEN - 3].rstrip()}..."

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        """Genera el embedding e indexa/actualiza el incidente en incident_embeddings."""
        document_text = f"{title.strip()}\n{raw_text.strip()}".strip()
        embedding = self._embed_text(document_text)

        with self._connect() as conn:
            self._ensure_schema(conn)
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO incident_embeddings (
                        incident_id, title, raw_text, component, status, embedding
                    )
                    VALUES (%s, %s, %s, %s, %s, %s::vector)
                    ON CONFLICT (incident_id) DO UPDATE SET
                        title = EXCLUDED.title,
                        raw_text = EXCLUDED.raw_text,
                        component = EXCLUDED.component,
                        status = EXCLUDED.status,
                        embedding = EXCLUDED.embedding
                    """,
                    (
                        incident_id.strip(),
                        title.strip(),
                        raw_text.strip(),
                        component.strip(),
                        status,
                        Vector(embedding),
                    ),
                )
            conn.commit()

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        """Busca incidentes similares por distancia coseno en pgvector."""
        if not query_text or not query_text.strip() or limit <= 0:
            return []

        query_vector = Vector(self._embed_text(query_text.strip()))
        excluded_id = (
            exclude_incident_id.strip()
            if exclude_incident_id and exclude_incident_id.strip()
            else None
        )

        if only_open and excluded_id:
            sql = _SQL_SEARCH_OPEN_EXCLUDE
            params: list[Any] = [
                query_vector,
                query_vector,
                float(min_similarity),
                excluded_id,
                query_vector,
                int(limit),
            ]
        elif only_open:
            sql = _SQL_SEARCH_OPEN
            params = [
                query_vector,
                query_vector,
                float(min_similarity),
                query_vector,
                int(limit),
            ]
        elif excluded_id:
            sql = _SQL_SEARCH_ALL_EXCLUDE
            params = [
                query_vector,
                query_vector,
                float(min_similarity),
                excluded_id,
                query_vector,
                int(limit),
            ]
        else:
            sql = _SQL_SEARCH_ALL
            params = [
                query_vector,
                query_vector,
                float(min_similarity),
                query_vector,
                int(limit),
            ]

        with self._connect() as conn:
            self._ensure_schema(conn)
            with conn.cursor() as cursor:
                cursor.execute(sql, params)
                rows = cursor.fetchall()

        return [
            SimilarIncidentMatch(
                incident_id=row["incident_id"],
                title=row["title"],
                component=row["component"],
                status=row["status"],
                similarity_score=float(row["similarity_score"]),
                snippet=self._build_snippet(row["raw_text"]),
            )
            for row in rows
        ]

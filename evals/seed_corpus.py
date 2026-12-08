"""Siembra reproducible y aislada del corpus semilla en db-eval (PostgreSQL + pgvector)."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
from typing import Any, Optional, TypedDict
from urllib.parse import urlparse

import psycopg

from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.pgvector_semantic_store import PgVectorIncidentSemanticStore
from src.application.ports import IncidentRepositoryPort, IncidentSemanticSearchPort
from src.domain.models import Incident, SeverityLevel, TeamName

DEFAULT_SAMPLE_PATH = Path("data/sample_incidents.json")

SEED_INCIDENT_IDS: tuple[str, ...] = (
    "INC-1001",
    "INC-1002",
    "INC-1003",
    "INC-1004",
    "INC-1005",
    "INC-1007",
    "INC-1009",
    "INC-1010",
)

EXCLUDED_DUPLICATE_IDS: frozenset[str] = frozenset({"INC-1006", "INC-1008"})

_PLACEHOLDER_GEMINI_KEYS: frozenset[str] = frozenset(
    {
        "",
        "tu_api_key_de_google_ai_studio",
        "reemplaza_con_tu_clave_de_google_ai_studio",
    }
)


class CanonicalMetadata(TypedDict):
    """Metadatos canónicos limpios para cada incidente del corpus semilla."""

    title: str
    component: str
    severity: SeverityLevel
    recommended_team: TeamName
    duplicate_group_key: str


CANONICAL_METADATA: dict[str, CanonicalMetadata] = {
    "INC-1001": {
        "title": "Caída de gateway de pagos con HTTP 502",
        "component": "payments-gateway",
        "severity": "P0",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "payments-gateway:http-502-outage",
    },
    "INC-1002": {
        "title": "Cuenta de usuario bloqueada tras intentos de acceso",
        "component": "auth-service",
        "severity": "P1",
        "recommended_team": "Security-IAM",
        "duplicate_group_key": "auth-service:account-locked",
    },
    "INC-1003": {
        "title": "Latencia alta en dashboard de reportes históricos",
        "component": "reporting-dashboard",
        "severity": "P2",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "reporting-dashboard:high-latency",
    },
    "INC-1004": {
        "title": "Cambio de color del botón de exportar CSV",
        "component": "web-ui",
        "severity": "P3",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "web-ui:csv-button-color",
    },
    "INC-1005": {
        "title": "Saturación de conexiones (94%) en PostgreSQL primario",
        "component": "billing-db",
        "severity": "P0",
        "recommended_team": "Data-DBA",
        "duplicate_group_key": "billing-db:connection-pool-exhaustion",
    },
    "INC-1007": {
        "title": "Fuga cross-tenant en reporte PDF por parámetro company_id",
        "component": "reporting-pdf",
        "severity": "P0",
        "recommended_team": "Security-IAM",
        "duplicate_group_key": "reporting-pdf:idor-company-id",
    },
    "INC-1009": {
        "title": "Demora en exportación mensual a Excel",
        "component": "reporting-export",
        "severity": "P2",
        "recommended_team": "Backend-Core",
        "duplicate_group_key": "reporting-export:excel-slowness",
    },
    "INC-1010": {
        "title": "Rotación programada de certificado TLS en staging",
        "component": "staging-ingress",
        "severity": "P2",
        "recommended_team": "Platform-SRE",
        "duplicate_group_key": "staging-ingress:tls-cert-rotation",
    },
}


def resolve_eval_database_url(
    eval_database_url: Optional[str] = None,
    app_database_url: Optional[str] = None,
) -> str:
    """Resuelve y valida EVAL_DATABASE_URL garantizando aislamiento total respecto a db."""
    raw_eval_url = (
        eval_database_url
        if eval_database_url is not None
        else os.getenv("EVAL_DATABASE_URL", "")
    ).strip()

    if not raw_eval_url:
        raise ValueError(
            "EVAL_DATABASE_URL no está configurada. Debe apuntar a una base de datos "
            "PostgreSQL aislada (por ejemplo, postgresql://incidentops:incidentops@localhost:5433/incidentops_eval)."
        )

    parsed = urlparse(raw_eval_url)
    if parsed.scheme not in {"postgresql", "postgres"}:
        raise ValueError(
            f"EVAL_DATABASE_URL debe usar esquema PostgreSQL ('postgresql://' o 'postgres://'), "
            f"se recibió: {parsed.scheme!r}."
        )

    db_name = parsed.path.lstrip("/")
    if not db_name or not db_name.endswith("_eval"):
        raise ValueError(
            f"Guarda de seguridad: el nombre de la base de datos en EVAL_DATABASE_URL "
            f"debe terminar en '_eval', se recibió: {db_name!r}."
        )

    raw_app_url = (
        app_database_url
        if app_database_url is not None
        else os.getenv("DATABASE_URL", "")
    ).strip()

    if raw_app_url and raw_eval_url == raw_app_url:
        raise ValueError(
            "Guarda de seguridad: EVAL_DATABASE_URL no puede coincidir con DATABASE_URL."
        )

    return raw_eval_url


def reset_eval_tables(eval_dsn: str) -> None:
    """Trunca incident_embeddings e incidents si existen en db-eval."""
    validated_dsn = resolve_eval_database_url(eval_database_url=eval_dsn)

    with psycopg.connect(validated_dsn) as conn:
        with conn.cursor() as cursor:
            for table_name in ("incident_embeddings", "incidents"):
                cursor.execute("SELECT to_regclass(%s)", (f"public.{table_name}",))
                row = cursor.fetchone()
                if row is not None and row[0] is not None:
                    cursor.execute(f"TRUNCATE TABLE {table_name}")
        conn.commit()


def _load_sample_incidents(sample_path: Path | str) -> dict[str, dict[str, Any]]:
    path = Path(sample_path)
    raw_items: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return {str(item["id"]): item for item in raw_items}


def load_seed_corpus(
    sample_path: Path | str = DEFAULT_SAMPLE_PATH,
) -> list[dict[str, Any]]:
    """Carga los 8 incidentes canónicos desde sample_incidents.json excluyendo INC-1006 e INC-1008."""
    incidents_by_id = _load_sample_incidents(sample_path)
    records: list[dict[str, Any]] = []
    for incident_id in SEED_INCIDENT_IDS:
        if incident_id in EXCLUDED_DUPLICATE_IDS:
            continue
        if incident_id not in incidents_by_id:
            raise ValueError(
                f"El incidente canónico {incident_id!r} no existe en {sample_path}."
            )
        raw_item = incidents_by_id[incident_id]
        meta = CANONICAL_METADATA[incident_id]
        records.append(
            {
                "incident_id": incident_id,
                "created_at": str(raw_item["created_at"]),
                "raw_text": str(raw_item["raw_text"]),
                **meta,
                "status": "OPEN",
            }
        )
    return records


def seed_eval_corpus(
    repository: IncidentRepositoryPort,
    semantic_store: Optional[IncidentSemanticSearchPort] = None,
    sample_path: Path | str = DEFAULT_SAMPLE_PATH,
) -> list[str]:
    """Siembra los 8 incidentes canónicos en repository y (opcionalmente) en semantic_store."""
    records = load_seed_corpus(sample_path=sample_path)
    seeded_ids: list[str] = []

    for record in records:
        incident = Incident(
            incident_id=record["incident_id"],
            title=record["title"],
            component=record["component"],
            severity=record["severity"],
            status="OPEN",
            created_at=datetime.fromisoformat(record["created_at"]),
            recommended_team=record["recommended_team"],
            duplicate_group_key=record["duplicate_group_key"],
        )

        repository.save_incident(
            incident,
            duplicate_group_key=record["duplicate_group_key"],
        )

        if semantic_store is not None:
            semantic_store.index_incident(
                incident_id=incident.incident_id,
                title=incident.title,
                raw_text=record["raw_text"],
                component=incident.component,
                status="OPEN",
            )

        seeded_ids.append(incident.incident_id)

    return seeded_ids


def prepare_eval_environment(
    sample_path: Path | str = DEFAULT_SAMPLE_PATH,
) -> list[str]:
    """Valida EVAL_DATABASE_URL, limpia tablas en db-eval y siembra los 8 incidentes canónicos."""
    eval_dsn = resolve_eval_database_url()
    reset_eval_tables(eval_dsn)

    repository = create_repository(database_url=eval_dsn)
    semantic_store = PgVectorIncidentSemanticStore(dsn=eval_dsn)

    return seed_eval_corpus(
        repository=repository,
        semantic_store=semantic_store,
        sample_path=sample_path,
    )


def _require_gemini_api_key() -> str:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key in _PLACEHOLDER_GEMINI_KEYS:
        raise ValueError(
            "GEMINI_API_KEY no está configurada o contiene un valor de ejemplo. "
            "Configúrala en .env antes de ejecutar evals.seed_corpus."
        )
    return api_key


def main() -> None:
    """Punto de entrada CLI para preparar y sembrar el corpus de evaluación en db-eval."""
    _require_gemini_api_key()
    resolve_eval_database_url()
    seeded_ids = prepare_eval_environment()
    print(f"Sembrados e indexados {len(seeded_ids)} incidentes en db-eval:")
    for incident_id in seeded_ids:
        print(f" - {incident_id}")


if __name__ == "__main__":
    main()

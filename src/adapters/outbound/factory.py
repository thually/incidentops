"""Fábrica de adaptadores secundarios configurada vía DATABASE_URL."""

import os
from pathlib import Path
from typing import Optional

from src.adapters.outbound.postgres_repository import PostgresIncidentRepository
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort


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


get_incident_repository = create_repository

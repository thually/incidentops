"""Pruebas de aceptación BDD para el Hito 004 (specs/004-postgres-container-runtime/spec.md)."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from typer.testing import CliRunner

from src.adapters.inbound.api.app import create_app
from src.adapters.outbound.factory import create_repository
from src.adapters.outbound.postgres_repository import PostgresIncidentRepository
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort
from src.domain.models import Incident


class _UnavailableRepositoryStub:
    """Doble de prueba que simula fallo de conectividad en base de datos."""

    def save_incident(self, incident: Incident, duplicate_group_key: str = "") -> None:
        return None

    def get_incident(self, incident_id: str) -> None:
        return None

    def find_open_duplicates(self, duplicate_group_key: str) -> list[Incident]:
        return []

    def list_active_incidents(
        self, component_filter: str | None = None
    ) -> list[Incident]:
        return []

    def check_health(self) -> bool:
        return False


def test_bdd_health_endpoint_200_connected(tmp_path: Path) -> None:
    """Escenario 1 (HTTP): GET /health ejecuta SELECT 1 y responde 200 OK."""
    # Given un repositorio SQLite operativo
    repo = SQLiteIncidentRepository(db_path=str(tmp_path / "health_ok.db"))
    client = TestClient(create_app(repository=repo))

    # When el operador consulta GET /health
    response = client.get("/health")

    # Then responde 200 OK con status=ok y database=connected
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}


def test_bdd_health_endpoint_503_unavailable() -> None:
    """Escenario 2 (HTTP): GET /health ante fallo de conectividad retorna 503."""
    # Given un adaptador cuya conectividad falla (check_health -> False)
    client = TestClient(create_app(repository=_UnavailableRepositoryStub()))

    # When el operador consulta GET /health
    response = client.get("/health")

    # Then responde 503 Service Unavailable con status=error y database=unavailable
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}


def test_bdd_factory_selects_sqlite_and_postgres_implementing_port(
    tmp_path: Path, monkeypatch
) -> None:
    """Escenario 3: Selección dual SQLite / PostgreSQL vía DATABASE_URL cumpliendo el puerto."""
    # Default sin DATABASE_URL -> SQLite en memoria
    monkeypatch.delenv("DATABASE_URL", raising=False)
    default_repo = create_repository()
    assert isinstance(default_repo, SQLiteIncidentRepository)
    assert isinstance(default_repo, IncidentRepositoryPort)

    # SQLite explícito por archivo
    sqlite_repo = create_repository(f"sqlite:///{tmp_path / 'local.db'}")
    assert isinstance(sqlite_repo, SQLiteIncidentRepository)
    assert isinstance(sqlite_repo, IncidentRepositoryPort)

    # PostgreSQL explícito sin requerir demonio activo para validar contrato
    pg_repo = create_repository("postgresql://incidentops:incidentops@db:5432/incidentops")
    assert isinstance(pg_repo, PostgresIncidentRepository)
    assert isinstance(pg_repo, IncidentRepositoryPort)

    # Esquema no soportado rechazado explícitamente
    with pytest.raises(ValueError):
        create_repository("mysql://user:pass@localhost:3306/db")


def test_bdd_cli_health_command(
    tmp_path: Path, monkeypatch, cli_runner: CliRunner, cli_app
) -> None:
    """Escenario 1 y 2 (CLI): Comando health con código 0 (ok) y código 1 (error)."""
    # Caso operativo con SQLite
    db_file = tmp_path / "cli_health.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    ok_res = cli_runner.invoke(cli_app, ["health"])
    assert ok_res.exit_code == 0
    assert json.loads(ok_res.stdout) == {"status": "ok", "database": "connected"}

    # Caso de indisponibilidad simulando fallo en PostgreSQL inaccesible
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://incidentops:incidentops@127.0.0.1:1/incidentops?connect_timeout=1",
    )
    err_res = cli_runner.invoke(cli_app, ["health"])
    assert err_res.exit_code == 1
    assert json.loads(err_res.stdout) == {"status": "error", "database": "unavailable"}


def test_bdd_container_files_structure() -> None:
    """Escenario 4: Estructura reproducible de Dockerfile, .dockerignore y docker-compose.yml."""
    root = Path(__file__).resolve().parent.parent

    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.12-slim" in dockerfile
    assert "uv" in dockerfile
    assert "uvicorn" in dockerfile

    dockerignore = (root / ".dockerignore").read_text(encoding="utf-8")
    for ignored in (".venv", ".git", "__pycache__", ".pytest_cache"):
        assert ignored in dockerignore

    compose = (root / "docker-compose.yml").read_text(encoding="utf-8")
    assert "pgvector/pgvector:pg16" in compose
    assert "pg_isready" in compose
    assert "DATABASE_URL" in compose
    assert "service_healthy" in compose
    assert "/health" in compose

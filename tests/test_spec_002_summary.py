"""Pruebas de aceptación BDD para el Hito 002 (specs/002-active-incidents-summary/spec.md)."""

from datetime import datetime
import json
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from src.adapters.inbound.api.app import create_app
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.ports import IncidentRepositoryPort
from src.domain.models import Incident


def _seed_sample_incidents(repo: SQLiteIncidentRepository) -> None:
    """Puebla incidentes activos (OPEN, IN_PROGRESS) y resueltos (RESOLVED) para pruebas."""
    repo.save_incident(
        Incident(
            incident_id="INC-2001",
            title="HTTP 502 en pasarela de pagos",
            component="payments-gateway",
            severity="P0",
            status="OPEN",
            created_at=datetime(2026, 11, 20, 10, 0, 0),
        )
    )
    repo.save_incident(
        Incident(
            incident_id="INC-2002",
            title="Latencia alta en reportes",
            component="reporting-api",
            severity="P2",
            status="IN_PROGRESS",
            created_at=datetime(2026, 11, 20, 11, 0, 0),
        )
    )
    repo.save_incident(
        Incident(
            incident_id="INC-2003",
            title="Incidente resuelto de pagos",
            component="payments-gateway",
            severity="P0",
            status="RESOLVED",
            created_at=datetime(2026, 11, 20, 9, 0, 0),
            resolved_at=datetime(2026, 11, 20, 9, 20, 0),
        )
    )


def test_sqlite_repository_implements_port() -> None:
    """Verifica el cumplimiento contractual de IncidentRepositoryPort."""
    repo = SQLiteIncidentRepository(db_path=":memory:")
    assert isinstance(repo, IncidentRepositoryPort)
    assert repo.check_health() is True


def test_bdd_global_active_incidents_summary_excludes_resolved(tmp_path: Path) -> None:
    """Escenario 1: Resumen global excluyendo incidentes RESOLVED."""
    # Given existen incidentes OPEN, IN_PROGRESS y RESOLVED en almacenamiento aislado
    db_file = tmp_path / "h002_global.db"
    repo = SQLiteIncidentRepository(db_path=str(db_file))
    _seed_sample_incidents(repo)
    client = TestClient(create_app(repository=repo))

    # When el operador solicita el resumen global para un reference_time determinista
    response = client.get(
        "/api/v1/incidents/summary",
        params={"reference_time": "2026-11-20T12:00:00"},
    )

    # Then retorna 200 OK excluyendo RESOLVED y evaluando SLA determinista
    assert response.status_code == 200
    data = response.json()
    assert data["total_active"] == 2
    assert data["breached_count"] == 1
    ids = [item["incident_id"] for item in data["incidents"]]
    assert ids == ["INC-2001", "INC-2002"]
    assert data["incidents"][0]["elapsed_minutes"] == 120
    assert data["incidents"][0]["is_breached"] is True
    assert data["incidents"][0]["requires_escalation"] is True
    assert data["incidents"][1]["elapsed_minutes"] == 60
    assert data["incidents"][1]["is_breached"] is False


def test_bdd_filtered_active_incidents_summary_by_component(tmp_path: Path) -> None:
    """Escenario 2: Resumen filtrado por componente."""
    # Given existen incidentes activos en distintos componentes
    db_file = tmp_path / "h002_filter.db"
    repo = SQLiteIncidentRepository(db_path=str(db_file))
    _seed_sample_incidents(repo)
    client = TestClient(create_app(repository=repo))

    # When el operador consulta el resumen filtrando por reporting-api
    response = client.get(
        "/api/v1/incidents/summary",
        params={
            "component": "reporting-api",
            "reference_time": "2026-11-20T12:00:00",
        },
    )

    # Then retorna únicamente los activos de reporting-api recalculando los conteos
    assert response.status_code == 200
    data = response.json()
    assert data["total_active"] == 1
    assert data["breached_count"] == 0
    assert len(data["incidents"]) == 1
    assert data["incidents"][0]["incident_id"] == "INC-2002"
    assert data["incidents"][0]["component"] == "reporting-api"


def test_bdd_empty_active_incidents_summary(tmp_path: Path) -> None:
    """Escenario 3: Manejo de estado vacío sin incidentes activos."""
    # Given un repositorio aislado sin incidentes activos
    db_file = tmp_path / "h002_empty.db"
    repo = SQLiteIncidentRepository(db_path=str(db_file))
    client = TestClient(create_app(repository=repo))

    # When el operador consulta el resumen global
    response = client.get("/api/v1/incidents/summary")

    # Then retorna 200 OK con total_active=0, breached_count=0 e incidents=[]
    assert response.status_code == 200
    assert response.json() == {
        "total_active": 0,
        "breached_count": 0,
        "incidents": [],
    }


def test_bdd_cli_summary_parity(
    tmp_path: Path, monkeypatch, cli_runner: CliRunner, cli_app
) -> None:
    """Escenario 4: Paridad de consulta desde la terminal (CLI)."""
    # Given almacenamiento aislado configurado vía DATABASE_URL
    db_file = tmp_path / "h002_cli.db"
    repo = SQLiteIncidentRepository(db_path=str(db_file))
    _seed_sample_incidents(repo)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")

    # When el operador ejecuta el subcomando summary con filtros
    result = cli_runner.invoke(
        cli_app,
        [
            "summary",
            "--component",
            "payments-gateway",
            "--reference-time",
            "2026-11-20T12:00:00",
        ],
    )

    # Then finaliza con código 0 e imprime JSON equivalente al canal HTTP
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert data["total_active"] == 1
    assert data["breached_count"] == 1
    assert data["incidents"][0]["incident_id"] == "INC-2001"
    assert data["incidents"][0]["is_breached"] is True

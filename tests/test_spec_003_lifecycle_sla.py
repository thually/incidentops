"""Pruebas de aceptación BDD para el Hito 003 (specs/003-incident-lifecycle-sla/spec.md)."""

from datetime import datetime
import json
from pathlib import Path
import re

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from src.adapters.inbound.api.app import create_app
from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.domain.models import Incident


def test_bdd_create_incident_without_duplicates_returns_201(tmp_path: Path) -> None:
    """Escenario 1: Registro inicial 201 sin duplicados previos."""
    # Given almacenamiento aislado sin incidentes equivalentes abiertos
    repo = SQLiteIncidentRepository(db_path=str(tmp_path / "h003_s1.db"))
    client = TestClient(create_app(repository=repo))

    # When se registra un incidente nuevo omitiendo incident_id
    response = client.post(
        "/api/v1/incidents",
        json={
            "title": "Caída en pasarela de pagos",
            "raw_text": "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway.",
        },
    )

    # Then responde 201 Created con ID autogenerado INC-<HEX8> y sin duplicados
    assert response.status_code == 201
    data = response.json()
    assert re.fullmatch(r"INC-[0-9A-F]{8}", data["incident_id"])
    assert data["severity"] == "P0"
    assert data["component"] == "payments-gateway"
    assert data["recommended_team"] == "Backend-Core"
    assert data["duplicate_group_key"] == "payments-gateway:http-502"
    assert data["is_duplicate"] is False
    assert data["duplicate_of"] == []
    assert data["status"] == "OPEN"

    # Y rechaza campos vacíos con 422
    bad_response = client.post(
        "/api/v1/incidents",
        json={"title": "   ", "raw_text": "Error 502"},
    )
    assert bad_response.status_code == 422


def test_bdd_create_incident_detects_open_duplicates_ignoring_resolved(
    tmp_path: Path,
) -> None:
    """Escenario 2: Detección de duplicado abierto 201 ignorando RESOLVED."""
    # Given existe un incidente abierto y otro RESOLVED con la misma clave de duplicado
    repo = SQLiteIncidentRepository(db_path=str(tmp_path / "h003_s2.db"))
    repo.save_incident(
        Incident(
            incident_id="INC-OPEN01",
            title="Caída previa abierta",
            component="payments-gateway",
            severity="P0",
            status="ESCALATION_REQUIRED",
            created_at=datetime(2026, 11, 20, 10, 0, 0),
        ),
        duplicate_group_key="payments-gateway:http-502",
    )
    repo.save_incident(
        Incident(
            incident_id="INC-RES001",
            title="Caída previa resuelta",
            component="payments-gateway",
            severity="P0",
            status="RESOLVED",
            created_at=datetime(2026, 11, 19, 10, 0, 0),
            resolved_at=datetime(2026, 11, 19, 10, 30, 0),
        ),
        duplicate_group_key="payments-gateway:http-502",
    )
    client = TestClient(create_app(repository=repo))

    # When se registra un nuevo incidente equivalente
    response = client.post(
        "/api/v1/incidents",
        json={
            "incident_id": "INC-NEW002",
            "title": "Nuevo error 502 en pagos",
            "raw_text": "Otra vez cayó la pasarela de cobros con error 502.",
        },
    )

    # Then retorna 201 con is_duplicate=True y duplicate_of=['INC-OPEN01']
    assert response.status_code == 201
    data = response.json()
    assert data["is_duplicate"] is True
    assert data["duplicate_of"] == ["INC-OPEN01"]
    assert "INC-RES001" not in data["duplicate_of"]
    assert "INC-NEW002" not in data["duplicate_of"]


def test_bdd_audit_p2_business_hours_sla_deterministic(tmp_path: Path) -> None:
    """Escenario 3: Auditoría determinista de SLA en horario hábil."""
    # Given un incidente P2 registrado viernes 2026-11-06T17:00:00
    repo = SQLiteIncidentRepository(db_path=str(tmp_path / "h003_s3.db"))
    client = TestClient(create_app(repository=repo))
    create_resp = client.post(
        "/api/v1/incidents",
        json={
            "incident_id": "INC-P2TEST",
            "title": "Latencia en reportes",
            "raw_text": "El dashboard de reportes tarda 4.5 segundos con más de 10,000 órdenes.",
            "created_at": "2026-11-06T17:00:00",
        },
    )
    assert create_resp.status_code == 201
    assert create_resp.json()["severity"] == "P2"

    # When se consulta su SLA el lunes 2026-11-09T09:00:00
    sla_resp = client.get(
        "/api/v1/incidents/INC-P2TEST/sla",
        params={"reference_time": "2026-11-09T09:00:00"},
    )

    # Then retorna 200 OK con 120 minutos hábiles (60 vie + 60 lun)
    assert sla_resp.status_code == 200
    assert sla_resp.json() == {
        "incident_id": "INC-P2TEST",
        "severity": "P2",
        "elapsed_minutes": 120,
        "allowed_minutes": 480,
        "remaining_minutes": 360,
        "is_breached": False,
        "requires_escalation": False,
    }


def test_bdd_audit_sla_not_found_and_invalid_reference_time(tmp_path: Path) -> None:
    """Escenario 4: SLA para ID inexistente (404) y reference_time < created_at (422)."""
    repo = SQLiteIncidentRepository(db_path=str(tmp_path / "h003_s4.db"))
    client = TestClient(create_app(repository=repo))

    # When se consulta un ID inexistente -> 404 Not Found
    not_found_resp = client.get("/api/v1/incidents/INC-MISSING/sla")
    assert not_found_resp.status_code == 404

    # Given un incidente creado el 2026-11-10T10:00:00
    client.post(
        "/api/v1/incidents",
        json={
            "incident_id": "INC-TIME01",
            "title": "Fallo 502",
            "raw_text": "El gateway de pagos devuelve HTTP 502.",
            "created_at": "2026-11-10T10:00:00",
        },
    )

    # When reference_time es anterior a created_at -> 422 Unprocessable Entity
    invalid_time_resp = client.get(
        "/api/v1/incidents/INC-TIME01/sla",
        params={"reference_time": "2026-11-10T09:00:00"},
    )
    assert invalid_time_resp.status_code == 422


def test_bdd_cli_create_and_sla_parity(
    tmp_path: Path, monkeypatch, cli_runner: CliRunner, cli_app
) -> None:
    """Escenario 5: Paridad equivalente mediante comandos CLI create y sla."""
    # Given almacenamiento aislado vía DATABASE_URL
    db_file = tmp_path / "h003_cli.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")

    # When el operador ejecuta create
    create_res = cli_runner.invoke(
        cli_app,
        [
            "create",
            "--incident-id",
            "INC-CLI001",
            "--title",
            "Latencia en reportes",
            "--raw-text",
            "El dashboard de reportes tarda 4.5 segundos con más de 10,000 órdenes.",
            "--created-at",
            "2026-11-06T17:00:00",
        ],
    )
    assert create_res.exit_code == 0
    created_data = json.loads(create_res.stdout)
    assert created_data["incident_id"] == "INC-CLI001"
    assert created_data["severity"] == "P2"
    assert created_data["is_duplicate"] is False
    assert created_data["duplicate_of"] == []

    # And luego ejecuta sla para el mismo incidente
    sla_res = cli_runner.invoke(
        cli_app,
        [
            "sla",
            "--incident-id",
            "INC-CLI001",
            "--reference-time",
            "2026-11-09T09:00:00",
        ],
    )
    assert sla_res.exit_code == 0
    sla_data = json.loads(sla_res.stdout)
    assert sla_data["elapsed_minutes"] == 120
    assert sla_data["remaining_minutes"] == 360
    assert sla_data["is_breached"] is False

    # And ante entradas inválidas o ID inexistente retorna código 1
    err_create = cli_runner.invoke(
        cli_app, ["create", "--title", "   ", "--raw-text", "Error"]
    )
    assert err_create.exit_code == 1

    err_sla = cli_runner.invoke(cli_app, ["sla", "--incident-id", "INC-NOEXISTE"])
    assert err_sla.exit_code == 1


def test_naive_and_aware_timestamps_and_domain_fields_persisted(tmp_path: Path) -> None:
    """Verifica normalización naive/aware en SLA y persistencia de recommended_team/dup_key."""
    repo = SQLiteIncidentRepository(db_path=str(tmp_path / "h003_tz.db"))
    client = TestClient(create_app(repository=repo))

    client.post(
        "/api/v1/incidents",
        json={
            "incident_id": "INC-TZ001",
            "title": "Caída 502",
            "raw_text": "El gateway de pagos devuelve HTTP 502.",
            "created_at": "2026-11-10T10:00:00",
        },
    )
    persisted = repo.get_incident("INC-TZ001")
    assert persisted is not None
    assert persisted.recommended_team == "Backend-Core"
    assert persisted.duplicate_group_key == "payments-gateway:http-502"

    sla_resp = client.get(
        "/api/v1/incidents/INC-TZ001/sla",
        params={"reference_time": "2026-11-10T10:30:00Z"},
    )
    assert sla_resp.status_code == 200
    assert sla_resp.json()["elapsed_minutes"] == 30

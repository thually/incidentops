"""Pruebas de aceptación BDD para el Hito 001 (specs/001-triage-endpoint-manual.md)."""

import json

from fastapi.testclient import TestClient
import pytest
from typer.testing import CliRunner


def test_scenario_1_critical_http_502_payment_gateway(client: TestClient) -> None:
    """Escenario 1: Caída crítica HTTP 502 en pasarela de pagos."""
    # Given el servicio HTTP está disponible
    payload = {
        "incident_id": "INC-1001",
        "raw_text": (
            "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway "
            "en todas las transacciones con tarjeta de crédito."
        ),
    }

    # When el cliente envía POST /api/v1/incidents/triage
    response = client.post("/api/v1/incidents/triage", json=payload)

    # Then retorna 200 OK con la clasificación P0 determinista
    assert response.status_code == 200
    data = response.json()
    assert data["incident_id"] == "INC-1001"
    assert data["severity"] == "P0"
    assert data["component"] == "payments-gateway"
    assert data["recommended_team"] == "Backend-Core"
    assert data["duplicate_group_key"] == "payments-gateway:http-502"
    assert "rationale" in data and data["rationale"]
    assert data["consistency_ratio"] == 1.0


def test_scenario_2_account_lockout_mentions_today_no_p0_false_positive(
    client: TestClient,
) -> None:
    """Escenario 2: Cuenta individual bloqueada mencionando 'hoy' sin falso positivo P0."""
    # Given un reporte de bloqueo individual que menciona urgencia temporal
    payload = {
        "incident_id": "INC-1002",
        "raw_text": (
            "He intentado ingresar a mi cuenta tres veces y ahora aparece bloqueada. "
            "Necesito acceder hoy mismo."
        ),
    }

    # When el cliente envía POST /api/v1/incidents/triage
    response = client.post("/api/v1/incidents/triage", json=payload)

    # Then retorna 200 OK sin falso positivo P0 y enruta a Security-IAM
    assert response.status_code == 200
    data = response.json()
    assert data["severity"] == "P3"
    assert data["severity"] != "P0"
    assert data["recommended_team"] == "Security-IAM"
    assert data["component"] == "auth-identity"


@pytest.mark.parametrize(
    "payload",
    [
        {"incident_id": "INC-9001", "raw_text": "   "},
        {"incident_id": "", "raw_text": "Error en pasarela"},
        {"incident_id": "  ", "raw_text": ""},
    ],
)
def test_scenario_3_empty_or_whitespace_inputs_return_422(
    client: TestClient, payload: dict[str, str]
) -> None:
    """Escenario 3: Entradas vacías o con solo espacios retornan 422."""
    # When el cliente envía datos vacíos o solo espacios
    response = client.post("/api/v1/incidents/triage", json=payload)

    # Then retorna 422 Unprocessable Entity
    assert response.status_code == 422


def test_scenario_4_cli_parity_json_output(
    cli_runner: CliRunner, cli_app
) -> None:
    """Escenario 4: Paridad en CLI ejecutando triage --incident-id ... --raw-text ..."""
    # When el operador ejecuta el subcomando triage
    result = cli_runner.invoke(
        cli_app,
        [
            "triage",
            "--incident-id",
            "INC-1001",
            "--raw-text",
            "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta.",
        ],
    )

    # Then finaliza con código 0 e imprime JSON válido equivalente al HTTP
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert data["incident_id"] == "INC-1001"
    assert data["severity"] == "P0"
    assert data["recommended_team"] == "Backend-Core"
    assert data["component"] == "payments-gateway"
    assert data["duplicate_group_key"] == "payments-gateway:http-502"


def test_scenario_5_cli_empty_inputs_exit_1(
    cli_runner: CliRunner, cli_app
) -> None:
    """Escenario 5: Validación de entradas vacías en CLI retorna código 1."""
    # When el operador envía campos vacíos o solo espacios
    result = cli_runner.invoke(
        cli_app,
        ["triage", "--incident-id", "", "--raw-text", "   "],
    )

    # Then finaliza con código de salida 1
    assert result.exit_code == 1

"""Fixtures compartidos para pruebas de aceptación BDD de IncidentOps."""

from fastapi.testclient import TestClient
import pytest
from typer.testing import CliRunner

from src.adapters.inbound.api.app import create_app
from src.adapters.inbound.cli import app as typer_app


@pytest.fixture
def client() -> TestClient:
    """Cliente HTTP de pruebas sobre la aplicación FastAPI."""
    return TestClient(create_app())


@pytest.fixture
def cli_runner() -> CliRunner:
    """Ejecutor de pruebas para la CLI de Typer."""
    return CliRunner()


@pytest.fixture
def cli_app():
    """Aplicación CLI de IncidentOps."""
    return typer_app

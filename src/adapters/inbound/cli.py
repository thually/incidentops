"""Adaptador primario CLI (Typer) para IncidentOps."""

from dataclasses import asdict
from datetime import datetime
import json
from typing import Optional

import typer

from src.adapters.outbound.factory import create_repository
from src.application.services import (
    IncidentNotFoundError,
    IncidentService,
    ValidationError,
)
from src.domain.models import IncidentStatus

app = typer.Typer(help="CLI de IncidentOps para triaje y operaciones.")


def _json_default(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


@app.callback()
def main() -> None:
    """Comandos de terminal para IncidentOps."""


@app.command("triage")
def triage_command(
    incident_id: str = typer.Option(..., "--incident-id", help="Identificador del incidente."),
    raw_text: str = typer.Option(..., "--raw-text", help="Descripción textual del incidente."),
) -> None:
    """Clasifica un reporte de incidente e imprime el resultado en formato JSON."""
    service = IncidentService()
    try:
        result = service.triage_incident(incident_id=incident_id, raw_text=raw_text)
    except ValidationError as exc:
        typer.echo(f"Error de validación: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(json.dumps(asdict(result), ensure_ascii=False))


@app.command("create")
def create_command(
    title: str = typer.Option(..., "--title", help="Título breve del incidente."),
    raw_text: str = typer.Option(..., "--raw-text", help="Descripción textual del incidente."),
    incident_id: Optional[str] = typer.Option(
        None, "--incident-id", help="Identificador opcional del incidente."
    ),
    created_at: Optional[str] = typer.Option(
        None, "--created-at", help="Fecha de creación ISO-8601 opcional."
    ),
    status: IncidentStatus = typer.Option(
        "OPEN", "--status", help="Estado inicial del incidente."
    ),
) -> None:
    """Registra un incidente de forma persistente y detecta duplicados abiertos."""
    parsed_created_at: Optional[datetime] = None
    if created_at is not None:
        try:
            parsed_created_at = datetime.fromisoformat(created_at)
        except ValueError as exc:
            typer.echo(f"Error de validación en --created-at: {exc}", err=True)
            raise typer.Exit(code=1) from exc

    repository = create_repository()
    service = IncidentService(repository=repository)
    try:
        result = service.create_incident(
            title=title,
            raw_text=raw_text,
            incident_id=incident_id,
            created_at=parsed_created_at,
            status=status,
        )
    except ValidationError as exc:
        typer.echo(f"Error de validación: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(json.dumps(asdict(result), ensure_ascii=False, default=_json_default))


@app.command("sla")
def sla_command(
    incident_id: str = typer.Option(..., "--incident-id", help="Identificador del incidente."),
    reference_time: Optional[str] = typer.Option(
        None, "--reference-time", help="Instante de referencia ISO-8601."
    ),
) -> None:
    """Audita el SLA de un incidente registrado en un instante de referencia."""
    parsed_ref_time: Optional[datetime] = None
    if reference_time is not None:
        try:
            parsed_ref_time = datetime.fromisoformat(reference_time)
        except ValueError as exc:
            typer.echo(f"Error de validación en --reference-time: {exc}", err=True)
            raise typer.Exit(code=1) from exc

    repository = create_repository()
    service = IncidentService(repository=repository)
    try:
        sla_eval = service.evaluate_incident_sla(
            incident_id=incident_id,
            reference_time=parsed_ref_time,
        )
    except (IncidentNotFoundError, ValidationError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc

    typer.echo(json.dumps(asdict(sla_eval), ensure_ascii=False))


@app.command("summary")
def summary_command(
    component: Optional[str] = typer.Option(
        None, "--component", help="Filtrar incidentes activos por componente."
    ),
    reference_time: Optional[str] = typer.Option(
        None, "--reference-time", help="Instante de referencia ISO-8601."
    ),
) -> None:
    """Consulta el resumen de incidentes activos e imprime el resultado en JSON."""
    parsed_ref_time: Optional[datetime] = None
    if reference_time is not None:
        try:
            parsed_ref_time = datetime.fromisoformat(reference_time)
        except ValueError as exc:
            typer.echo(f"Error de validación en --reference-time: {exc}", err=True)
            raise typer.Exit(code=1) from exc

    repository = create_repository()
    service = IncidentService(repository=repository)
    summary = service.get_active_incidents_summary(
        component_filter=component,
        reference_time=parsed_ref_time,
    )
    typer.echo(json.dumps(asdict(summary), ensure_ascii=False))


@app.command("health")
def health_command() -> None:
    """Verifica la conectividad real con la base de datos configurada."""
    repository = create_repository()
    service = IncidentService(repository=repository)
    if service.check_health():
        typer.echo(json.dumps({"status": "ok", "database": "connected"}))
        return
    typer.echo(json.dumps({"status": "error", "database": "unavailable"}))
    raise typer.Exit(code=1)


if __name__ == "__main__":
    app()

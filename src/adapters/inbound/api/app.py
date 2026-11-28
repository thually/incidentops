"""Aplicación FastAPI para exponer los casos de uso de IncidentOps."""

from dataclasses import asdict
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.responses import JSONResponse

from src.adapters.inbound.api.schemas import (
    ActiveIncidentItem,
    ActiveIncidentsSummaryResponse,
    CreateIncidentRequest,
    HealthResponse,
    IncidentCreatedResponse,
    SLAEvaluationResponse,
    TriageRequest,
    TriageResponse,
)
from src.adapters.outbound.factory import create_incident_service
from src.application.ports import IncidentRepositoryPort
from src.application.services import (
    IncidentNotFoundError,
    IncidentService,
    ValidationError,
)


def create_app(
    repository: Optional[IncidentRepositoryPort] = None,
    service: Optional[IncidentService] = None,
) -> FastAPI:
    """Construye y configura la instancia de FastAPI."""
    fastapi_app = FastAPI(title="IncidentOps API", version="0.1.0")
    if service is None:
        service = (
            IncidentService(repository=repository)
            if repository is not None
            else create_incident_service()
        )

    @fastapi_app.get(
        "/health",
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse}},
    )
    def health_endpoint() -> JSONResponse:
        if service.check_health():
            body = HealthResponse(status="ok", database="connected")
            return JSONResponse(
                status_code=status.HTTP_200_OK,
                content=body.model_dump(),
            )
        body = HealthResponse(status="error", database="unavailable")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=body.model_dump(),
        )

    @fastapi_app.post(
        "/api/v1/incidents/triage",
        response_model=TriageResponse,
        status_code=status.HTTP_200_OK,
    )
    def triage_incident_endpoint(payload: TriageRequest) -> TriageResponse:
        try:
            result = service.triage_incident(
                incident_id=payload.incident_id,
                raw_text=payload.raw_text,
            )
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        return TriageResponse(**asdict(result))

    @fastapi_app.post(
        "/api/v1/incidents",
        response_model=IncidentCreatedResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def create_incident_endpoint(
        payload: CreateIncidentRequest,
    ) -> IncidentCreatedResponse:
        try:
            result = service.create_incident(
                title=payload.title,
                raw_text=payload.raw_text,
                incident_id=payload.incident_id,
                created_at=payload.created_at,
                status=payload.status,
            )
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        return IncidentCreatedResponse(**asdict(result))

    @fastapi_app.get(
        "/api/v1/incidents/summary",
        response_model=ActiveIncidentsSummaryResponse,
        status_code=status.HTTP_200_OK,
    )
    def get_active_incidents_summary_endpoint(
        component: Optional[str] = Query(default=None),
        reference_time: Optional[datetime] = Query(default=None),
    ) -> ActiveIncidentsSummaryResponse:
        summary = service.get_active_incidents_summary(
            component_filter=component,
            reference_time=reference_time,
        )
        return ActiveIncidentsSummaryResponse(
            total_active=summary.total_active,
            breached_count=summary.breached_count,
            incidents=[ActiveIncidentItem(**asdict(item)) for item in summary.incidents],
        )

    @fastapi_app.get(
        "/api/v1/incidents/{incident_id}/sla",
        response_model=SLAEvaluationResponse,
        status_code=status.HTTP_200_OK,
    )
    def get_incident_sla_endpoint(
        incident_id: str,
        reference_time: Optional[datetime] = Query(default=None),
    ) -> SLAEvaluationResponse:
        try:
            sla_eval = service.evaluate_incident_sla(
                incident_id=incident_id,
                reference_time=reference_time,
            )
        except IncidentNotFoundError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(exc),
            ) from exc
        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        return SLAEvaluationResponse(**asdict(sla_eval))

    return fastapi_app


app = create_app()

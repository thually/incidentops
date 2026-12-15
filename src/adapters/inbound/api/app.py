"""Aplicación FastAPI para exponer los casos de uso de IncidentOps."""

from dataclasses import asdict
from datetime import datetime
import hmac
import logging
import os
import sys
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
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


GENERIC_INTERNAL_ERROR_DETAIL = (
    "Error interno inesperado al procesar la solicitud."
)


def _configure_api_logger() -> logging.Logger:
    logger = logging.getLogger("incidentops.api")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


api_logger = _configure_api_logger()


def _verify_optional_api_key(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> None:
    """Exige X-API-Key en tiempo constante solo cuando INCIDENTOPS_API_KEY está configurada."""
    expected_key = os.getenv("INCIDENTOPS_API_KEY", "").strip()
    if not expected_key:
        return

    provided_key = (x_api_key or "").strip()
    if not provided_key or not hmac.compare_digest(provided_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Clave de API inválida o ausente.",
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

    @fastapi_app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        api_logger.error(
            "Error interno no controlado en %s %s: %s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": GENERIC_INTERNAL_ERROR_DETAIL},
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
        dependencies=[Depends(_verify_optional_api_key)],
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
        dependencies=[Depends(_verify_optional_api_key)],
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
        dependencies=[Depends(_verify_optional_api_key)],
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
        dependencies=[Depends(_verify_optional_api_key)],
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

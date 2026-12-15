"""Esquemas Pydantic v2 para el adaptador HTTP de IncidentOps."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from src.domain.models import IncidentStatus, SeverityLevel, TeamName


class TriageRequest(BaseModel):
    """Carga útil de entrada para clasificar un reporte de incidente."""

    incident_id: str = Field(..., max_length=64)
    raw_text: str = Field(..., max_length=4000)

    @field_validator("incident_id", "raw_text")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("El campo no puede estar vacío ni contener solo espacios.")
        return value.strip()


class TriageResponse(BaseModel):
    """Respuesta HTTP con todos los campos de TriageResult."""

    incident_id: str
    severity: SeverityLevel
    component: str
    rationale: str
    recommended_team: TeamName
    duplicate_group_key: str
    consistency_ratio: float
    strategy: str = "heuristic"
    similar_incident_ids: List[str] = Field(default_factory=list)


class ActiveIncidentItem(BaseModel):
    """Detalle de un incidente activo y su evaluación SLA."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    elapsed_minutes: int
    is_breached: bool
    requires_escalation: bool


class ActiveIncidentsSummaryResponse(BaseModel):
    """Respuesta HTTP del resumen de incidentes activos."""

    total_active: int
    breached_count: int
    incidents: List[ActiveIncidentItem]


class CreateIncidentRequest(BaseModel):
    """Carga útil de entrada para registrar un incidente persistente."""

    title: str = Field(..., max_length=200)
    raw_text: str = Field(..., max_length=4000)
    incident_id: Optional[str] = Field(default=None, max_length=64)
    created_at: Optional[datetime] = None
    status: IncidentStatus = "OPEN"

    @field_validator("title", "raw_text")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("El campo no puede estar vacío ni contener solo espacios.")
        return value.strip()


class IncidentCreatedResponse(BaseModel):
    """Respuesta HTTP 201 Created tras registrar un incidente."""

    incident_id: str
    title: str
    status: IncidentStatus
    created_at: datetime
    severity: SeverityLevel
    component: str
    rationale: str
    recommended_team: TeamName
    duplicate_group_key: str
    consistency_ratio: float
    is_duplicate: bool
    duplicate_of: List[str]
    triage_strategy: str = "heuristic"
    similar_incident_ids: List[str] = Field(default_factory=list)


class SLAEvaluationResponse(BaseModel):
    """Respuesta HTTP de auditoría determinista de SLA."""

    incident_id: str
    severity: SeverityLevel
    elapsed_minutes: int
    allowed_minutes: int
    remaining_minutes: int
    is_breached: bool
    requires_escalation: bool


class HealthResponse(BaseModel):
    """Respuesta HTTP de conectividad operativa."""

    status: str
    database: str

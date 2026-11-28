"""Servicios de aplicación y casos de uso compartidos de IncidentOps."""

from dataclasses import dataclass, field
from datetime import datetime
import logging
import sys
from typing import List, Optional
import uuid

from src.application.ports import (
    DuplicateDetectorPort,
    IncidentRepositoryPort,
    IncidentSemanticSearchPort,
    TriageClassifierPort,
)
from src.domain.models import (
    Incident,
    IncidentStatus,
    SLAEvaluation,
    SeverityLevel,
    SimilarIncidentMatch,
    TeamName,
    TriageResult,
)
from src.domain.sla_calculator import evaluate_sla_status
from src.domain.triage_rules import classify_incident_report


def _configure_stderr_logger() -> logging.Logger:
    logger = logging.getLogger("incidentops.application")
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


logger = _configure_stderr_logger()


class ValidationError(ValueError):
    """Error de validación de entrada en casos de uso de aplicación."""


class IncidentNotFoundError(LookupError):
    """Error cuando el incidente solicitado no existe en el almacenamiento."""


@dataclass(frozen=True)
class ActiveIncidentSummaryItem:
    """Detalle de un incidente activo junto con su evaluación de SLA."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    elapsed_minutes: int
    is_breached: bool
    requires_escalation: bool


@dataclass(frozen=True)
class ActiveIncidentsSummary:
    """Resumen consolidado de incidentes activos y su cumplimiento de SLA."""

    total_active: int
    breached_count: int
    incidents: List[ActiveIncidentSummaryItem]


@dataclass(frozen=True)
class IncidentCreationResult:
    """Resultado de crear un incidente con clasificación y detección de duplicados."""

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
    similar_incident_ids: List[str] = field(default_factory=list)


class IncidentService:
    """Orquesta los casos de uso de IncidentOps de forma independiente al canal."""

    def __init__(
        self,
        repository: Optional[IncidentRepositoryPort] = None,
        semantic_store: Optional[IncidentSemanticSearchPort] = None,
        duplicate_detector: Optional[DuplicateDetectorPort] = None,
        triage_classifier: Optional[TriageClassifierPort] = None,
    ) -> None:
        self._repository = repository
        self._semantic_store = semantic_store
        self._duplicate_detector = duplicate_detector
        self._triage_classifier = triage_classifier

    def check_health(self) -> bool:
        """Verifica la conectividad operativa con el repositorio configurado."""
        if self._repository is None:
            return False
        return self._repository.check_health()

    def _classify_report(self, incident_id: str, raw_text: str) -> TriageResult:
        """Ejecuta el clasificador inyectado o el motor determinista por defecto."""
        if self._triage_classifier is not None:
            return self._triage_classifier.classify(
                incident_id=incident_id,
                raw_text=raw_text,
            )
        return classify_incident_report(
            incident_id=incident_id,
            raw_text=raw_text,
        )

    def triage_incident(self, incident_id: str, raw_text: str) -> TriageResult:
        """Valida las entradas y ejecuta el triaje sin persistencia."""
        if not isinstance(incident_id, str) or not incident_id.strip():
            raise ValidationError("El campo 'incident_id' no puede estar vacío.")
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise ValidationError("El campo 'raw_text' no puede estar vacío.")

        return self._classify_report(
            incident_id=incident_id.strip(),
            raw_text=raw_text.strip(),
        )

    def create_incident(
        self,
        title: str,
        raw_text: str,
        incident_id: Optional[str] = None,
        created_at: Optional[datetime] = None,
        status: IncidentStatus = "OPEN",
    ) -> IncidentCreationResult:
        """Clasifica, detecta duplicados abiertos y persiste un nuevo incidente."""
        if self._repository is None:
            raise RuntimeError("Se requiere un repositorio configurado para registrar incidentes.")
        if not isinstance(title, str) or not title.strip():
            raise ValidationError("El campo 'title' no puede estar vacío.")
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise ValidationError("El campo 'raw_text' no puede estar vacío.")

        final_id = (
            incident_id.strip()
            if isinstance(incident_id, str) and incident_id.strip()
            else f"INC-{uuid.uuid4().hex[:8].upper()}"
        )
        final_title = title.strip()
        final_raw_text = raw_text.strip()
        final_created_at = created_at or datetime.now()

        triage = self._classify_report(
            incident_id=final_id,
            raw_text=final_raw_text,
        )

        if self._duplicate_detector is not None:
            dup_result = self._duplicate_detector.detect_open_duplicates(
                incident_id=final_id,
                title=final_title,
                raw_text=final_raw_text,
                duplicate_group_key=triage.duplicate_group_key,
            )
            is_duplicate = dup_result.is_duplicate
            duplicate_of = list(dup_result.duplicate_of)
        else:
            existing_duplicates = self._repository.find_open_duplicates(
                triage.duplicate_group_key
            )
            duplicate_of = [
                item.incident_id
                for item in existing_duplicates
                if item.incident_id != final_id
            ]
            is_duplicate = len(duplicate_of) > 0

        incident = Incident(
            incident_id=final_id,
            title=final_title,
            component=triage.component,
            severity=triage.severity,
            status=status,
            created_at=final_created_at,
            recommended_team=triage.recommended_team,
            duplicate_group_key=triage.duplicate_group_key,
        )
        self._repository.save_incident(
            incident,
            duplicate_group_key=triage.duplicate_group_key,
        )

        if self._semantic_store is not None:
            try:
                self._semantic_store.index_incident(
                    incident_id=final_id,
                    title=final_title,
                    raw_text=final_raw_text,
                    component=triage.component,
                    status=status,
                )
            except Exception as exc:
                logger.warning(
                    "No se pudo indexar semánticamente el incidente '%s' "
                    "(el registro principal se conservó): %s",
                    final_id,
                    exc,
                )

        return IncidentCreationResult(
            incident_id=final_id,
            title=final_title,
            status=status,
            created_at=final_created_at,
            severity=triage.severity,
            component=triage.component,
            rationale=triage.rationale,
            recommended_team=triage.recommended_team,
            duplicate_group_key=triage.duplicate_group_key,
            consistency_ratio=triage.consistency_ratio,
            is_duplicate=is_duplicate,
            duplicate_of=duplicate_of,
            triage_strategy=triage.strategy,
            similar_incident_ids=list(triage.similar_incident_ids),
        )

    def search_similar_incidents(
        self,
        query: str,
        limit: int = 5,
        only_open: bool = True,
        min_similarity: float = 0.45,
    ) -> List[SimilarIncidentMatch]:
        """Busca incidentes semánticamente similares usando el puerto vectorial."""
        if not isinstance(query, str) or not query.strip():
            raise ValidationError("El campo 'query' no puede estar vacío.")
        if not isinstance(limit, int) or limit <= 0:
            raise ValidationError("El campo 'limit' debe ser un entero mayor que cero.")
        if self._semantic_store is None:
            raise RuntimeError(
                "El almacén de búsqueda semántica (pgvector) no está configurado o disponible."
            )

        return self._semantic_store.search_similar(
            query_text=query.strip(),
            limit=limit,
            only_open=only_open,
            min_similarity=min_similarity,
        )

    def evaluate_incident_sla(
        self,
        incident_id: str,
        reference_time: Optional[datetime] = None,
    ) -> SLAEvaluation:
        """Consulta y evalúa el SLA determinista de un incidente registrado."""
        if self._repository is None:
            raise RuntimeError("Se requiere un repositorio configurado para consultar SLA.")
        if not isinstance(incident_id, str) or not incident_id.strip():
            raise ValidationError("El campo 'incident_id' no puede estar vacío.")

        incident = self._repository.get_incident(incident_id.strip())
        if incident is None:
            raise IncidentNotFoundError(f"Incidente '{incident_id.strip()}' no encontrado.")

        eval_time = reference_time or datetime.now(tz=incident.created_at.tzinfo)
        try:
            return evaluate_sla_status(incident, reference_time=eval_time)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def get_active_incidents_summary(
        self,
        component_filter: Optional[str] = None,
        reference_time: Optional[datetime] = None,
    ) -> ActiveIncidentsSummary:
        """Consulta incidentes activos y evalúa su SLA de forma determinista."""
        if self._repository is None:
            raise RuntimeError("Se requiere un repositorio configurado para consultar incidentes.")

        active_incidents = self._repository.list_active_incidents(
            component_filter=component_filter
        )

        items: List[ActiveIncidentSummaryItem] = []
        breached_count = 0

        for incident in active_incidents:
            eval_time = reference_time or datetime.now(tz=incident.created_at.tzinfo)
            sla_eval = evaluate_sla_status(incident, reference_time=eval_time)
            if sla_eval.is_breached:
                breached_count += 1
            items.append(
                ActiveIncidentSummaryItem(
                    incident_id=incident.incident_id,
                    title=incident.title,
                    component=incident.component,
                    severity=incident.severity,
                    status=incident.status,
                    elapsed_minutes=sla_eval.elapsed_minutes,
                    is_breached=sla_eval.is_breached,
                    requires_escalation=sla_eval.requires_escalation,
                )
            )

        return ActiveIncidentsSummary(
            total_active=len(items),
            breached_count=breached_count,
            incidents=items,
        )

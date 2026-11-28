"""Puertos secundarios (interfaces) de la capa de aplicación."""

from typing import List, Optional, Protocol, runtime_checkable

from src.domain.models import (
    DuplicateDetectionResult,
    Incident,
    IncidentStatus,
    SimilarIncidentMatch,
    TriageResult,
)


@runtime_checkable
class IncidentRepositoryPort(Protocol):
    """Puerto de persistencia para la gestión de incidentes."""

    def save_incident(self, incident: Incident, duplicate_group_key: str = "") -> None:
        """Persiste o actualiza un incidente en el almacenamiento."""
        ...

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        """Recupera un incidente por su identificador, o None si no existe."""
        ...

    def find_open_duplicates(self, duplicate_group_key: str) -> List[Incident]:
        """Lista incidentes activos que comparten la misma clave de duplicado."""
        ...

    def list_active_incidents(
        self, component_filter: Optional[str] = None
    ) -> List[Incident]:
        """Lista incidentes activos (OPEN e IN_PROGRESS), opcionalmente filtrados por componente."""
        ...

    def check_health(self) -> bool:
        """Verifica la conectividad operativa con el motor de persistencia."""
        ...


@runtime_checkable
class IncidentSemanticSearchPort(Protocol):
    """Puerto secundario para indexación y búsqueda semántica de incidentes."""

    def index_incident(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        component: str,
        status: IncidentStatus,
    ) -> None:
        """Genera el embedding e indexa/actualiza el incidente en el almacén vectorial."""
        ...

    def search_similar(
        self,
        query_text: str,
        limit: int = 5,
        only_open: bool = True,
        exclude_incident_id: str | None = None,
        min_similarity: float = 0.45,
    ) -> list[SimilarIncidentMatch]:
        """Busca incidentes semánticamente similares ordenados por similitud coseno."""
        ...


@runtime_checkable
class DuplicateDetectorPort(Protocol):
    """Puerto secundario para detección avanzada de duplicados abiertos."""

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        """Evalúa si un incidente es duplicado de otros incidentes abiertos."""
        ...


@runtime_checkable
class TriageClassifierPort(Protocol):
    """Puerto secundario para clasificación y enrutamiento de reportes de incidentes."""

    def classify(self, incident_id: str, raw_text: str) -> TriageResult:
        """Clasifica un reporte produciendo severidad, componente, equipo, clave y estrategia."""
        ...

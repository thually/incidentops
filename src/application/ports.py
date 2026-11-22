"""Puertos secundarios (interfaces) de la capa de aplicación."""

from typing import List, Optional, Protocol, runtime_checkable

from src.domain.models import Incident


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

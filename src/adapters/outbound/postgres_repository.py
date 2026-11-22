"""Adaptador secundario PostgreSQL sin ORM para IncidentOps (ADR-004)."""

from datetime import datetime
from typing import Any, Dict, List, Optional

import psycopg
from psycopg.rows import dict_row

from src.domain.models import Incident
from src.domain.sla_calculator import SLA_POLICY_TABLE


class PostgresIncidentRepository:
    """Implementación de IncidentRepositoryPort sobre PostgreSQL usando psycopg."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self._schema_initialized = False

    def _connect(self) -> psycopg.Connection[Dict[str, Any]]:
        return psycopg.connect(self.database_url, row_factory=dict_row)

    def _ensure_schema(self, conn: psycopg.Connection[Dict[str, Any]]) -> None:
        if self._schema_initialized:
            return
        with conn.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS sla_policies (
                    severity TEXT PRIMARY KEY,
                    max_resolution_minutes INTEGER NOT NULL,
                    operates_24x7 BOOLEAN NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    incident_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    component TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    resolved_at TEXT,
                    recommended_team TEXT,
                    duplicate_group_key TEXT NOT NULL DEFAULT ''
                )
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_incidents_component_status
                ON incidents (component, status)
                """
            )
            cursor.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_incidents_dup_key
                ON incidents (duplicate_group_key, status)
                """
            )
            for rule in SLA_POLICY_TABLE.values():
                cursor.execute(
                    """
                    INSERT INTO sla_policies (severity, max_resolution_minutes, operates_24x7)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (severity) DO UPDATE SET
                        max_resolution_minutes = EXCLUDED.max_resolution_minutes,
                        operates_24x7 = EXCLUDED.operates_24x7
                    """,
                    (rule.severity, rule.max_resolution_minutes, rule.operates_24x7),
                )
        conn.commit()
        self._schema_initialized = True

    def _row_to_incident(self, row: Dict[str, Any]) -> Incident:
        return Incident(
            incident_id=row["incident_id"],
            title=row["title"],
            component=row["component"],
            severity=row["severity"],
            status=row["status"],
            created_at=datetime.fromisoformat(row["created_at"]),
            resolved_at=(
                datetime.fromisoformat(row["resolved_at"]) if row["resolved_at"] else None
            ),
            recommended_team=row["recommended_team"],
            duplicate_group_key=row["duplicate_group_key"] or None,
        )

    def save_incident(self, incident: Incident, duplicate_group_key: str = "") -> None:
        dup_key = duplicate_group_key or incident.duplicate_group_key or ""
        with self._connect() as conn:
            self._ensure_schema(conn)
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO incidents (
                        incident_id, title, component, severity, status,
                        created_at, resolved_at, recommended_team, duplicate_group_key
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (incident_id) DO UPDATE SET
                        title = EXCLUDED.title,
                        component = EXCLUDED.component,
                        severity = EXCLUDED.severity,
                        status = EXCLUDED.status,
                        created_at = EXCLUDED.created_at,
                        resolved_at = EXCLUDED.resolved_at,
                        recommended_team = EXCLUDED.recommended_team,
                        duplicate_group_key = EXCLUDED.duplicate_group_key
                    """,
                    (
                        incident.incident_id,
                        incident.title,
                        incident.component,
                        incident.severity,
                        incident.status,
                        incident.created_at.isoformat(),
                        incident.resolved_at.isoformat() if incident.resolved_at else None,
                        incident.recommended_team,
                        dup_key,
                    ),
                )
            conn.commit()

    def get_incident(self, incident_id: str) -> Optional[Incident]:
        with self._connect() as conn:
            self._ensure_schema(conn)
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM incidents WHERE incident_id = %s",
                    (incident_id,),
                )
                row = cursor.fetchone()
        return self._row_to_incident(row) if row is not None else None

    def find_open_duplicates(self, duplicate_group_key: str) -> List[Incident]:
        if not duplicate_group_key:
            return []
        with self._connect() as conn:
            self._ensure_schema(conn)
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT * FROM incidents
                    WHERE duplicate_group_key = %s
                      AND status IN ('OPEN', 'IN_PROGRESS', 'ESCALATION_REQUIRED')
                    ORDER BY created_at ASC
                    """,
                    (duplicate_group_key,),
                )
                rows = cursor.fetchall()
        return [self._row_to_incident(row) for row in rows]

    def list_active_incidents(
        self, component_filter: Optional[str] = None
    ) -> List[Incident]:
        with self._connect() as conn:
            self._ensure_schema(conn)
            with conn.cursor() as cursor:
                if component_filter and component_filter.strip():
                    cursor.execute(
                        """
                        SELECT i.*
                        FROM incidents i
                        INNER JOIN sla_policies p ON i.severity = p.severity
                        WHERE i.component = %s
                          AND i.status IN ('OPEN', 'IN_PROGRESS')
                        ORDER BY i.created_at ASC
                        """,
                        (component_filter.strip(),),
                    )
                else:
                    cursor.execute(
                        """
                        SELECT i.*
                        FROM incidents i
                        INNER JOIN sla_policies p ON i.severity = p.severity
                        WHERE i.status IN ('OPEN', 'IN_PROGRESS')
                        ORDER BY i.created_at ASC
                        """
                    )
                rows = cursor.fetchall()
        return [self._row_to_incident(row) for row in rows]

    def check_health(self) -> bool:
        try:
            with self._connect() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT 1")
                    cursor.fetchone()
            return True
        except (psycopg.Error, OSError):
            return False

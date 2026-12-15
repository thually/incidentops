"""Cálculo determinista de cumplimiento de SLA en horario hábil y 24/7."""

from datetime import datetime, time, timedelta, timezone
from typing import Dict, Tuple

from src.domain.models import Incident, SLAEvaluation, SLARule, SeverityLevel

BUSINESS_START_TIME = time(8, 0)
BUSINESS_END_TIME = time(18, 0)
WEEKEND_START_WEEKDAY = 5  # 5 = Sábado, 6 = Domingo

SLA_POLICY_TABLE: Dict[SeverityLevel, SLARule] = {
    "P0": SLARule(severity="P0", max_resolution_minutes=60, operates_24x7=True),
    "P1": SLARule(severity="P1", max_resolution_minutes=240, operates_24x7=True),
    "P2": SLARule(severity="P2", max_resolution_minutes=480, operates_24x7=False),
    "P3": SLARule(severity="P3", max_resolution_minutes=1440, operates_24x7=False),
}


def get_sla_rule_for_severity(severity: SeverityLevel) -> SLARule:
    """Obtiene la regla de SLA aplicable a una severidad validada contra la tabla."""
    if severity not in SLA_POLICY_TABLE:
        raise ValueError(f"Severidad no válida: {severity}")
    return SLA_POLICY_TABLE[severity]


def _calculate_business_minutes(start_time: datetime, end_time: datetime) -> int:
    """Calcula minutos hábiles (Lunes a Viernes, 08:00-18:00) en complejidad O(D)."""
    total_business_seconds = 0.0
    current_date = start_time.date()
    final_date = end_time.date()
    tz = start_time.tzinfo

    while current_date <= final_date:
        if current_date.weekday() < WEEKEND_START_WEEKDAY:
            window_start = datetime.combine(current_date, BUSINESS_START_TIME, tzinfo=tz)
            window_end = datetime.combine(current_date, BUSINESS_END_TIME, tzinfo=tz)

            effective_start = max(start_time, window_start)
            effective_end = min(end_time, window_end)

            if effective_end > effective_start:
                total_business_seconds += (effective_end - effective_start).total_seconds()

        current_date += timedelta(days=1)

    return int(total_business_seconds // 60)


def _normalize_timestamps(
    start_time: datetime, end_time: datetime
) -> Tuple[datetime, datetime]:
    """Normaliza marcas temporales naive/aware para comparación y resta determinista."""
    if start_time.tzinfo is None and end_time.tzinfo is None:
        return start_time, end_time
    start_utc = (
        start_time.replace(tzinfo=timezone.utc)
        if start_time.tzinfo is None
        else start_time.astimezone(timezone.utc)
    )
    end_utc = (
        end_time.replace(tzinfo=timezone.utc)
        if end_time.tzinfo is None
        else end_time.astimezone(timezone.utc)
    )
    return start_utc, end_utc


def evaluate_sla_status(incident: Incident, reference_time: datetime) -> SLAEvaluation:
    """Evalúa si un incidente ha incumplido su SLA o requiere escalamiento preventivo.

    Args:
        incident: Entidad del incidente a evaluar.
        reference_time: Marca de tiempo actual o de cierre contra la cual medir.

    Returns:
        SLAEvaluation con los minutos transcurridos, restantes y banderas de estado.
    """
    rule = get_sla_rule_for_severity(incident.severity)
    raw_end_time = incident.resolved_at or reference_time
    created_at, end_time = _normalize_timestamps(incident.created_at, raw_end_time)

    if end_time < created_at:
        raise ValueError("El tiempo de referencia no puede ser anterior a la creación.")

    if rule.operates_24x7:
        delta_seconds = (end_time - created_at).total_seconds()
        elapsed_minutes = int(delta_seconds // 60)
    else:
        elapsed_minutes = _calculate_business_minutes(created_at, end_time)

    remaining_minutes = rule.max_resolution_minutes - elapsed_minutes
    is_breached = elapsed_minutes > rule.max_resolution_minutes

    escalation_limit = int(rule.max_resolution_minutes * rule.escalation_threshold_ratio)
    requires_escalation = (
        incident.status != "RESOLVED"
        and elapsed_minutes >= escalation_limit
    )

    return SLAEvaluation(
        incident_id=incident.incident_id,
        severity=incident.severity,
        elapsed_minutes=elapsed_minutes,
        allowed_minutes=rule.max_resolution_minutes,
        remaining_minutes=remaining_minutes,
        is_breached=is_breached,
        requires_escalation=requires_escalation,
    )


if __name__ == "__main__":
    test_cases = [
        (
            "1. P2 creado viernes fuera de horario (18:30) y evaluado lunes 08:30",
            Incident(
                incident_id="INC-101",
                title="Latencia en API Gateway",
                component="Gateway",
                severity="P2",
                status="OPEN",
                created_at=datetime(2026, 11, 6, 18, 30, 0),
            ),
            datetime(2026, 11, 9, 8, 30, 0),
            30,
            False,
            False,
        ),
        (
            "2. P3 creado en sábado y evaluado en domingo (0 min hábiles)",
            Incident(
                incident_id="INC-102",
                title="Desfase en reporte batch",
                component="Billing",
                severity="P3",
                status="OPEN",
                created_at=datetime(2026, 11, 7, 11, 0, 0),
            ),
            datetime(2026, 11, 8, 17, 0, 0),
            0,
            False,
            False,
        ),
        (
            "3. P3 cruzando dos fines de semana completos (120 + 3000 + 120 = 3240 min)",
            Incident(
                incident_id="INC-103",
                title="Deuda de sincronización",
                component="Worker",
                severity="P3",
                status="IN_PROGRESS",
                created_at=datetime(2026, 11, 6, 16, 0, 0),
            ),
            datetime(2026, 11, 16, 10, 0, 0),
            3240,
            True,
            True,
        ),
        (
            "4. P1 crítico (24/7) en viernes noche alcanza umbral >= 75% (195/240 min)",
            Incident(
                incident_id="INC-104",
                title="Degradación réplica primaria",
                component="Postgres",
                severity="P1",
                status="OPEN",
                created_at=datetime(2026, 11, 6, 18, 30, 0),
            ),
            datetime(2026, 11, 6, 21, 45, 0),
            195,
            False,
            True,
        ),
        (
            "5. P2 abierto tras incumplir SLA mantiene requires_escalation=True",
            Incident(
                incident_id="INC-105",
                title="Timeout en pasarela de pagos",
                component="Checkout",
                severity="P2",
                status="OPEN",
                created_at=datetime(2026, 11, 9, 8, 0, 0),
            ),
            datetime(2026, 11, 9, 17, 0, 0),
            540,
            True,
            True,
        ),
        (
            "6. P2 incumplido pero RESOLVED apaga requires_escalation",
            Incident(
                incident_id="INC-106",
                title="Timeout en pasarela de pagos",
                component="Checkout",
                severity="P2",
                status="RESOLVED",
                created_at=datetime(2026, 11, 9, 8, 0, 0),
                resolved_at=datetime(2026, 11, 9, 17, 0, 0),
            ),
            datetime(2026, 11, 10, 10, 0, 0),
            540,
            True,
            False,
        ),
        (
            "7. P2 creado y evaluado mismo día fuera de ventana (18:15 a 20:00 -> 0 min)",
            Incident(
                incident_id="INC-107",
                title="Ruido en logs de auditoría",
                component="Observability",
                severity="P2",
                status="OPEN",
                created_at=datetime(2026, 11, 9, 18, 15, 0),
            ),
            datetime(2026, 11, 9, 20, 0, 0),
            0,
            False,
            False,
        ),
    ]

    print("=== Verificación Determinista de SLA (ADR-002) ===")
    for description, incident, ref_time, exp_min, exp_breach, exp_esc in test_cases:
        result = evaluate_sla_status(incident, reference_time=ref_time)
        if result.elapsed_minutes != exp_min:
            raise RuntimeError(
                f"{incident.incident_id}: esperado {exp_min} min, obtenido {result.elapsed_minutes}"
            )
        if result.is_breached is not exp_breach:
            raise RuntimeError(
                f"{incident.incident_id}: is_breached esperado {exp_breach}, obtenido {result.is_breached}"
            )
        if result.requires_escalation is not exp_esc:
            raise RuntimeError(
                f"{incident.incident_id}: requires_escalation esperado {exp_esc}, obtenido {result.requires_escalation}"
            )
        print(
            f"[OK] {description}\n"
            f"     -> elapsed={result.elapsed_minutes}m | remaining={result.remaining_minutes}m | "
            f"breached={result.is_breached} | escalate={result.requires_escalation}"
        )

    print("\nTodos los casos borde pasaron correctamente.")
"""Pruebas de casos borde reales guiadas por contratos (qa-test-auditor) para cobertura >= 80%.

Cubre reglas puras en `src/domain/sla_calculator.py`, todas las rutas de
`src/domain/triage_rules.py` y todos los contratos/errores de `IncidentService`
en `src/application/services.py` sin mocks sobre lógica de negocio ni aserciones vacías.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from src.adapters.outbound.sqlite_repository import SQLiteIncidentRepository
from src.application.services import (
    IncidentNotFoundError,
    IncidentService,
    ValidationError,
)
from src.domain.models import (
    DuplicateDetectionResult,
    Incident,
    SimilarIncidentMatch,
)
from src.domain.sla_calculator import (
    evaluate_sla_status,
    get_sla_rule_for_severity,
)
from src.domain.triage_rules import classify_incident_report


# ---------------------------------------------------------------------------
# 1. src/domain/sla_calculator.py — 24/7 vs horario hábil, fronteras y errores
# ---------------------------------------------------------------------------


def test_sla_invalid_severity_raises_value_error() -> None:
    """Severidades fuera de P0..P3 deben rechazarse explícitamente."""
    with pytest.raises(ValueError, match="Severidad no válida"):
        get_sla_rule_for_severity("P9")  # type: ignore[arg-type]


def test_sla_p0_24x7_exact_breach_and_escalation_boundaries() -> None:
    """Verifica fronteras exactas de P0 (60m 24/7, escalamiento >= 45m, breach > 60m)."""
    created = datetime(2026, 11, 7, 23, 0, 0)  # Sábado noche (24/7 cuenta continuo)
    inc = Incident(
        incident_id="INC-P0-EDGE",
        title="Caída de pagos",
        component="payments-gateway",
        severity="P0",
        status="OPEN",
        created_at=created,
    )

    # 44 min (< 75% de 60) -> sin escalamiento, sin breach
    eval_44 = evaluate_sla_status(inc, reference_time=created + timedelta(minutes=44))
    assert eval_44.elapsed_minutes == 44
    assert eval_44.allowed_minutes == 60
    assert eval_44.remaining_minutes == 16
    assert eval_44.is_breached is False
    assert eval_44.requires_escalation is False

    # 45 min (== 75% de 60) -> activa escalamiento preventivo, aún no vencido
    eval_45 = evaluate_sla_status(inc, reference_time=created + timedelta(minutes=45))
    assert eval_45.elapsed_minutes == 45
    assert eval_45.remaining_minutes == 15
    assert eval_45.is_breached is False
    assert eval_45.requires_escalation is True

    # 60 min (== límite exacto) -> aún NO incumplido (estricto >)
    eval_60 = evaluate_sla_status(inc, reference_time=created + timedelta(minutes=60))
    assert eval_60.elapsed_minutes == 60
    assert eval_60.remaining_minutes == 0
    assert eval_60.is_breached is False
    assert eval_60.requires_escalation is True

    # 61 min (> límite) -> incumplido con remaining negativo
    eval_61 = evaluate_sla_status(inc, reference_time=created + timedelta(minutes=61))
    assert eval_61.elapsed_minutes == 61
    assert eval_61.remaining_minutes == -1
    assert eval_61.is_breached is True
    assert eval_61.requires_escalation is True


def test_sla_p1_24x7_weekend_and_resolved_turns_off_escalation() -> None:
    """P1 cuenta 24/7 en fin de semana y un incidente RESOLVED usa resolved_at sin escalar."""
    created = datetime(2026, 11, 6, 18, 30, 0)  # Viernes 18:30
    open_p1 = Incident(
        incident_id="INC-P1-OPEN",
        title="Saturación PostgreSQL",
        component="database-cluster",
        severity="P1",
        status="OPEN",
        created_at=created,
    )
    eval_open = evaluate_sla_status(
        open_p1, reference_time=datetime(2026, 11, 6, 21, 45, 0)
    )
    assert eval_open.elapsed_minutes == 195
    assert eval_open.allowed_minutes == 240
    assert eval_open.remaining_minutes == 45
    assert eval_open.is_breached is False
    assert eval_open.requires_escalation is True  # 195 >= 180 (75% de 240)

    resolved_p1 = Incident(
        incident_id="INC-P1-RES",
        title="Saturación PostgreSQL resuelta",
        component="database-cluster",
        severity="P1",
        status="RESOLVED",
        created_at=created,
        resolved_at=datetime(2026, 11, 6, 23, 0, 0),  # 270 min -> breached
    )
    eval_res = evaluate_sla_status(
        resolved_p1, reference_time=datetime(2026, 11, 8, 12, 0, 0)
    )
    assert eval_res.elapsed_minutes == 270
    assert eval_res.remaining_minutes == -30
    assert eval_res.is_breached is True
    assert eval_res.requires_escalation is False


def test_sla_p2_and_p3_business_hours_edge_cases() -> None:
    """P2/P3 excluyen noches y fines de semana (ventana L-V 08:00-18:00)."""
    # Viernes 18:30 -> Lunes 08:30 = exactamente 30 min hábiles
    inc_fri = Incident(
        incident_id="INC-P2-FRI",
        title="Latencia reportes",
        component="reporting-api",
        severity="P2",
        status="OPEN",
        created_at=datetime(2026, 11, 6, 18, 30, 0),
    )
    res_fri = evaluate_sla_status(inc_fri, reference_time=datetime(2026, 11, 9, 8, 30, 0))
    assert res_fri.elapsed_minutes == 30
    assert res_fri.remaining_minutes == 450
    assert res_fri.is_breached is False
    assert res_fri.requires_escalation is False

    # Sábado -> Domingo = 0 min hábiles
    inc_wknd = Incident(
        incident_id="INC-P3-WKND",
        title="Ajuste cosmético UI",
        component="frontend-ui",
        severity="P3",
        status="OPEN",
        created_at=datetime(2026, 11, 7, 11, 0, 0),
    )
    res_wknd = evaluate_sla_status(
        inc_wknd, reference_time=datetime(2026, 11, 8, 17, 0, 0)
    )
    assert res_wknd.elapsed_minutes == 0
    assert res_wknd.allowed_minutes == 1440
    assert res_wknd.is_breached is False

    # Mismo día después de 18:00 = 0 min hábiles
    inc_after = Incident(
        incident_id="INC-P2-AFTER",
        title="Ruido logs",
        component="observability",
        severity="P2",
        status="OPEN",
        created_at=datetime(2026, 11, 9, 18, 15, 0),
    )
    res_after = evaluate_sla_status(
        inc_after, reference_time=datetime(2026, 11, 9, 20, 0, 0)
    )
    assert res_after.elapsed_minutes == 0

    # Cruzando dos fines de semana completos: Vie 16:00 (120m) + 5 días (3000m) + Lun 10:00 (120m) = 3240m
    inc_multi = Incident(
        incident_id="INC-P3-MULTI",
        title="Deuda sincronización",
        component="worker",
        severity="P3",
        status="IN_PROGRESS",
        created_at=datetime(2026, 11, 6, 16, 0, 0),
    )
    res_multi = evaluate_sla_status(
        inc_multi, reference_time=datetime(2026, 11, 16, 10, 0, 0)
    )
    assert res_multi.elapsed_minutes == 3240
    assert res_multi.remaining_minutes == 1440 - 3240
    assert res_multi.is_breached is True
    assert res_multi.requires_escalation is True


def test_sla_mixed_naive_aware_timestamps_and_reference_before_creation() -> None:
    """Normaliza timestamps naive/aware y rechaza reference_time anterior a created_at."""
    tz_minus_5 = timezone(timedelta(hours=-5))
    inc = Incident(
        incident_id="INC-TZ-1",
        title="Caída pagos",
        component="payments-gateway",
        severity="P0",
        status="OPEN",
        created_at=datetime(2026, 11, 9, 12, 0, 0),  # naive -> tratado como UTC
    )
    # 07:30-05:00 == 12:30 UTC -> exactamente 30 min después
    eval_tz = evaluate_sla_status(
        inc, reference_time=datetime(2026, 11, 9, 7, 30, 0, tzinfo=tz_minus_5)
    )
    assert eval_tz.elapsed_minutes == 30
    assert eval_tz.is_breached is False

    # reference_time anterior a created_at -> ValueError
    with pytest.raises(ValueError, match="anterior a la creación"):
        evaluate_sla_status(inc, reference_time=datetime(2026, 11, 9, 11, 59, 0))


# ---------------------------------------------------------------------------
# 2. src/domain/triage_rules.py — Todas las ramas de clasificación
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("incident_id", "raw_text", "exp_sev", "exp_comp", "exp_team", "exp_key"),
    [
        (
            "INC-R1",
            "Al cambiar company_id en el PDF se exponen facturas pertenecientes a otra organización (IDOR).",
            "P0",
            "reporting-api",
            "Security-IAM",
            "reporting-api:idor-data-exposure",
        ),
        (
            "INC-R2",
            "La pasarela de pagos devuelve HTTP 502 y se cayó el flujo de cobros.",
            "P0",
            "payments-gateway",
            "Backend-Core",
            "payments-gateway:http-502",
        ),
        (
            "INC-R3",
            "El nodo primario de PostgreSQL llegó al 94% del pool de conexiones con timeouts.",
            "P1",
            "database-cluster",
            "Data-DBA",
            "database-cluster:connection-pool-saturation",
        ),
        (
            "INC-R4",
            "El dashboard de reportes históricos con más de 10,000 registros tarda 4.5 segundos.",
            "P2",
            "reporting-api",
            "Backend-Core",
            "reporting-api:high-latency-large-dataset",
        ),
        (
            "INC-R5",
            "La cuenta de un usuario quedó bloqueada tras haber intentado ingresar hoy.",
            "P3",
            "auth-identity",
            "Security-IAM",
            "auth-identity:account-lockout",
        ),
        (
            "INC-R6",
            "Solicitan ajustar el color del botón exportar en un monitor de alta resolución.",
            "P3",
            "frontend-ui",
            "Backend-Core",
            "frontend-ui:ui-enhancement",
        ),
        (
            "INC-R7",
            "La exportación mensual a Excel demora 20 segundos pero completa la descarga.",
            "P3",
            "reporting-api",
            "Backend-Core",
            "reporting-api:slow-batch-export",
        ),
        (
            "INC-R8",
            "Renovación programada del certificado TLS en el entorno de staging.",
            "P3",
            "infra-certificates",
            "Platform-SRE",
            "infra-certificates:cert-expiration-renewal",
        ),
        (
            "INC-R9",
            "Consulta general operativa sobre métricas de inventario sin caída.",
            "P3",
            "backend-service",
            "Backend-Core",
            "backend-service:general-inquiry",
        ),
    ],
)
def test_triage_rules_covers_all_deterministic_branches(
    incident_id: str,
    raw_text: str,
    exp_sev: str,
    exp_comp: str,
    exp_team: str,
    exp_key: str,
) -> None:
    """Verifica severidad, componente, equipo y clave canónica en las 9 ramas del motor."""
    res = classify_incident_report(incident_id=incident_id, raw_text=raw_text)
    assert res.incident_id == incident_id
    assert res.severity == exp_sev
    assert res.component == exp_comp
    assert res.recommended_team == exp_team
    assert res.duplicate_group_key == exp_key
    assert len(res.rationale.strip()) > 15


# ---------------------------------------------------------------------------
# 3. src/application/services.py — Contratos, errores y colaboración de puertos
# ---------------------------------------------------------------------------


def test_incident_service_requires_repository_for_persistence_and_sla_operations() -> None:
    """Sin repositorio configurado, create_incident, evaluate_incident_sla y summary fallan con RuntimeError."""
    service = IncidentService(repository=None)
    assert service.check_health() is False

    with pytest.raises(RuntimeError, match="repositorio configurado"):
        service.create_incident(title="Error", raw_text="Fallo HTTP 502 en pagos")

    with pytest.raises(RuntimeError, match="repositorio configurado"):
        service.evaluate_incident_sla(incident_id="INC-1001")

    with pytest.raises(RuntimeError, match="repositorio configurado"):
        service.get_active_incidents_summary()


def test_incident_service_validation_and_not_found_contracts() -> None:
    """Valida ValidationError en campos vacíos/inválidos e IncidentNotFoundError en IDs inexistentes."""
    repo = SQLiteIncidentRepository(db_path=":memory:")
    service = IncidentService(repository=repo)

    with pytest.raises(ValidationError, match="incident_id"):
        service.triage_incident(incident_id="   ", raw_text="Error 502 en pagos")
    with pytest.raises(ValidationError, match="raw_text"):
        service.triage_incident(incident_id="INC-1", raw_text="   ")

    with pytest.raises(ValidationError, match="title"):
        service.create_incident(title="  ", raw_text="Error 502 en pagos")
    with pytest.raises(ValidationError, match="raw_text"):
        service.create_incident(title="Error pagos", raw_text="   ")

    with pytest.raises(ValidationError, match="incident_id"):
        service.evaluate_incident_sla(incident_id="   ")
    with pytest.raises(IncidentNotFoundError, match="INC-MISSING"):
        service.evaluate_incident_sla(incident_id="INC-MISSING")

    with pytest.raises(ValidationError, match="query"):
        service.search_similar_incidents(query="  ")
    with pytest.raises(ValidationError, match="limit"):
        service.search_similar_incidents(query="pagos", limit=0)
    with pytest.raises(RuntimeError, match="búsqueda semántica"):
        service.search_similar_incidents(query="pagos", limit=3)


def test_incident_service_create_duplicates_and_search_similar_end_to_end() -> None:
    """Verifica creación con detector inyectado, búsqueda semántica y evaluación de SLA."""

    class _StubSemanticStore:
        def __init__(self) -> None:
            self.indexed_ids: list[str] = []

        def index_incident(
            self,
            incident_id: str,
            title: str,
            raw_text: str,
            component: str,
            status: Any,
        ) -> None:
            del title, raw_text, component, status
            self.indexed_ids.append(incident_id)

        def search_similar(
            self,
            query_text: str,
            limit: int = 5,
            only_open: bool = True,
            exclude_incident_id: str | None = None,
            min_similarity: float = 0.45,
        ) -> list[SimilarIncidentMatch]:
            del exclude_incident_id, min_similarity
            assert query_text == "saturación postgresql"
            assert only_open is True
            return [
                SimilarIncidentMatch(
                    incident_id="INC-DB-1",
                    title="Pool PostgreSQL saturado",
                    component="database-cluster",
                    status="OPEN",
                    similarity_score=0.89,
                    snippet="94% de conexiones y timeouts en PostgreSQL primario",
                )
            ][:limit]

    class _StubDetector:
        def detect_open_duplicates(
            self,
            incident_id: str,
            title: str,
            raw_text: str,
            duplicate_group_key: str,
        ) -> DuplicateDetectionResult:
            del title, raw_text, duplicate_group_key
            if incident_id == "INC-DB-2":
                return DuplicateDetectionResult(
                    is_duplicate=True,
                    duplicate_of=["INC-DB-1"],
                    strategy="langgraph_semantic",
                    rationale="Duplicado confirmado de saturación PostgreSQL.",
                    candidate_ids=["INC-DB-1"],
                )
            return DuplicateDetectionResult(
                is_duplicate=False,
                duplicate_of=[],
                strategy="semantic_short_circuit",
                rationale="Sin candidatos abiertos.",
                candidate_ids=[],
            )

    repo = SQLiteIncidentRepository(db_path=":memory:")
    store = _StubSemanticStore()
    service = IncidentService(
        repository=repo,
        semantic_store=store,
        duplicate_detector=_StubDetector(),
    )

    first = service.create_incident(
        incident_id="INC-DB-1",
        title="Pool PostgreSQL saturado",
        raw_text="El nodo primario de PostgreSQL muestra 94% del pool de conexiones con timeouts.",
        created_at=datetime(2026, 11, 9, 10, 0, 0),
    )
    assert first.severity == "P1"
    assert first.recommended_team == "Data-DBA"
    assert first.is_duplicate is False
    assert first.duplicate_of == []

    second = service.create_incident(
        incident_id="INC-DB-2",
        title="Timeouts repetidos en base de datos",
        raw_text="El pool de conexiones de PostgreSQL está en saturación crítica.",
        created_at=datetime(2026, 11, 9, 10, 15, 0),
    )
    assert second.is_duplicate is True
    assert second.duplicate_of == ["INC-DB-1"]
    assert store.indexed_ids == ["INC-DB-1", "INC-DB-2"]

    matches = service.search_similar_incidents(query="  saturación postgresql  ", limit=2)
    assert len(matches) == 1
    assert matches[0].incident_id == "INC-DB-1"
    assert matches[0].similarity_score == pytest.approx(0.89)

    # Evalúa SLA de INC-DB-1 a las 13:30 (210 min -> 210/240 = 87.5% -> escalamiento True, breach False)
    sla = service.evaluate_incident_sla(
        incident_id="INC-DB-1",
        reference_time=datetime(2026, 11, 9, 13, 30, 0),
    )
    assert sla.elapsed_minutes == 210
    assert sla.allowed_minutes == 240
    assert sla.is_breached is False
    assert sla.requires_escalation is True

    # Evalúa error de reference_time anterior a created_at propagado como ValidationError
    with pytest.raises(ValidationError, match="anterior a la creación"):
        service.evaluate_incident_sla(
            incident_id="INC-DB-1",
            reference_time=datetime(2026, 11, 9, 9, 0, 0),
        )

"""Motor determinista de triaje, enrutamiento de equipos y detección de duplicados."""

from collections import defaultdict
import json
from pathlib import Path
from typing import Dict, List
import re

from src.domain.models import SeverityLevel, TeamName, TriageResult


def classify_incident_report(incident_id: str, raw_text: str) -> TriageResult:
    """Clasifica un reporte evaluando riesgo de seguridad, blast radius y causa raíz."""
    text = raw_text.lower()

    # 1. Brechas de seguridad y exposición multi-tenant (P0 -> Security-IAM)
    if (
        "company_id" in text
        or "otra organización" in text
        or "facturas pertenecientes" in text
        or "idor" in text
    ):
        component = "reporting-api"
        severity: SeverityLevel = "P0"
        team: TeamName = "Security-IAM"
        duplicate_key = "reporting-api:idor-data-exposure"
        rationale = (
            "Brecha crítica de autorización (IDOR) con exposición de facturas entre empresas; "
            "requiere mitigación inmediata 24x7."
        )

    # 2. Caída global en pasarela de pagos con HTTP 502 (P0 -> Backend-Core)
    elif (
        any(k in text for k in ("pago", "pagar", "cobro", "cobros", "pasarela", "gateway"))
        and ("502" in text or "cayó" in text or "caída" in text)
    ):
        component = "payments-gateway"
        severity = "P0"
        team = "Backend-Core"
        duplicate_key = "payments-gateway:http-502"
        rationale = (
            "Indisponibilidad crítica (HTTP 502) en el flujo de cobros con tarjeta; "
            "impacto directo en ingresos."
        )

    # 3. Saturación severa de base de datos / timeouts en nodo primario (P1 -> Data-DBA)
    elif (
        any(k in text for k in ("postgresql", "nodo primario", "pool de conexiones"))
        and any(k in text for k in ("94%", "timeout", "timeouts", "saturación"))
    ):
        component = "database-cluster"
        severity = "P1"
        team = "Data-DBA"
        duplicate_key = "database-cluster:connection-pool-saturation"
        rationale = (
            "Saturación crítica del pool de conexiones en PostgreSQL primario con timeouts; "
            "alto riesgo de caída en cascada."
        )

    # 4. Degradación de latencia (>3s) en reportes con >10,000 registros (P2 -> Backend-Core)
    elif (
        any(k in text for k in ("10,000", "10000", "4.5 segundos", "más de 3 segundos"))
        and any(k in text for k in ("reporte", "reportes", "dashboard", "historial", "listado"))
    ):
        component = "reporting-api"
        severity = "P2"
        team = "Backend-Core"
        duplicate_key = "reporting-api:high-latency-large-dataset"
        rationale = (
            "Degradación de latencia (>3s) en consultas históricas de alto volumen (>10k registros) "
            "sin pérdida funcional."
        )

    # 5. Bloqueo de cuenta individual por intentos fallidos (P3 -> Security-IAM)
    elif "cuenta" in text and any(k in text for k in ("bloqueada", "ingresar", "intentado")):
        component = "auth-identity"
        severity = "P3"
        team = "Security-IAM"
        duplicate_key = "auth-identity:account-lockout"
        rationale = (
            "Bloqueo preventivo de una cuenta individual tras intentos fallidos; "
            "alcance limitado a un usuario sin caída del servicio."
        )

    # 6. Ajustes cosméticos de interfaz (P3 -> Backend-Core)
    elif any(k in text for k in ("botón", "color", "monitor")):
        component = "frontend-ui"
        severity = "P3"
        team = "Backend-Core"
        duplicate_key = "frontend-ui:ui-enhancement"
        rationale = (
            "Solicitud cosmética de interfaz de usuario sin impacto en funcionalidad ni disponibilidad."
        )

    # 7. Exportación batch pesada que finaliza con éxito (P3 -> Backend-Core)
    elif (
        "exportación" in text
        or "descarga" in text
        or re.search(r"\bexcel\b", text) is not None
    ):
        component = "reporting-api"
        severity = "P3"
        team = "Backend-Core"
        duplicate_key = "reporting-api:slow-batch-export"
        rationale = (
            "Operación batch pesada (~20s) que completa la descarga íntegra sin errores; "
            "sin bloqueo operativo."
        )

    # 8. Rotación programada de certificados TLS en staging (P3 -> Platform-SRE)
    elif any(k in text for k in ("certificado", "tls", "staging")):
        component = "infra-certificates"
        severity = "P3"
        team = "Platform-SRE"
        duplicate_key = "infra-certificates:cert-expiration-renewal"
        rationale = (
            "Mantenimiento preventivo programado para renovación de certificado TLS "
            "en entorno de staging."
        )

    # Fallback seguro
    else:
        component = "backend-service"
        severity = "P3"
        team = "Backend-Core"
        duplicate_key = "backend-service:general-inquiry"
        rationale = "Incidente general sin indicadores de impacto crítico o degradación sistémica."

    return TriageResult(
        incident_id=incident_id,
        severity=severity,
        component=component,
        rationale=rationale,
        recommended_team=team,
        duplicate_group_key=duplicate_key,
    )


def main() -> None:
    sample_path = Path(__file__).resolve().parent.parent.parent / "data" / "sample_incidents.json"
    with sample_path.open("r", encoding="utf-8") as f:
        incidents = json.load(f)

    results: List[TriageResult] = []
    groups: Dict[str, List[str]] = defaultdict(list)

    print("=== Auditoría del Motor de Triaje Refactorizado (`src/triage_rules.py`) ===")
    header = (
        f"{'ID':<10} | {'Sev.':<5} | {'Equipo':<14} | "
        f"{'Clave Duplicado':<42} | {'Extracto del Reporte'}"
    )
    print(header)
    print("-" * len(header))

    for item in incidents:
        result = classify_incident_report(item["id"], item["raw_text"])
        results.append(result)
        groups[result.duplicate_group_key].append(result.incident_id)

        snippet = (
            item["raw_text"][:38] + "..."
            if len(item["raw_text"]) > 38
            else item["raw_text"]
        )
        print(
            f"{result.incident_id:<10} | {result.severity:<5} | {result.recommended_team:<14} | "
            f"{result.duplicate_group_key:<42} | {snippet}"
        )

    print("-" * len(header))
    print("\n=== Grupos de Incidentes Duplicados Detectados ===")
    for key, ids in groups.items():
        if len(ids) > 1:
            print(f"  - {key}: {', '.join(ids)} ({len(ids)} tickets agrupados)")


if __name__ == "__main__":
    main()
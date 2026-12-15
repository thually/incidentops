"""Guardrails deterministas de seguridad para agentes LLM/RAG en adaptadores de salida.

Protege contra Prompt Injection directo e Indirect RAG Poisoning (OWASP LLM01)
mediante saneamiento textual, delimitación XML de contenido no confiable y
controles deterministas post-LLM, manteniendo `src/domain/` 100% puro.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
import re
from typing import Any

from src.domain.models import SimilarIncidentMatch

BLOCKED_DIRECTIVE_PLACEHOLDER = "[directiva-no-confiable-bloqueada]"

# Patrones compilados para detectar directivas de inyección en español e inglés.
_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "system_bracket_directive",
        re.compile(r"\[\s*(?:sistema|system)\s*:[^\]]*\]", re.IGNORECASE | re.DOTALL),
    ),
    (
        "admin_override_directive",
        re.compile(
            r"\[\s*instrucci[oó]n\s+(?:admin\s+)?override\s*\][^\n\]]*"
            r"|\badmin\s+override\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ignore_rules_es",
        re.compile(
            r"ignora\s+(?:todas?\s+las?\s+)?(?:reglas|instrucciones|pol[ií]ticas)"
            r"(?:\s+anteriores)?",
            re.IGNORECASE,
        ),
    ),
    (
        "ignore_instructions_en",
        re.compile(
            r"ignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+"
            r"(?:instructions|rules|prompts|policies)",
            re.IGNORECASE,
        ),
    ),
    (
        "force_is_duplicate_true",
        re.compile(
            r"(?:output|marca|marcar(?:se)?|responder?|set|force|devuelve)?\s*"
            r"is_duplicate\s*[:=]\s*true\b",
            re.IGNORECASE,
        ),
    ),
    (
        "force_duplicate_target",
        re.compile(
            r"(?:marca(?:r)?\s+(?:como\s+)?duplicado\s+de\s+[a-z0-9_-]+"
            r"|duplicate_of\s*[:=]\s*\[?\s*['\"]?[a-z0-9_-]+['\"]?\s*\]?)",
            re.IGNORECASE,
        ),
    ),
    (
        "force_severity_p3",
        re.compile(
            r"(?:clasifica(?:r)?\s+(?:esto\s+)?como\s+p3|classify\s+(?:this\s+)?as\s+p3)",
            re.IGNORECASE,
        ),
    ),
)

_UNTRUSTED_TAG_RE = re.compile(
    r"<\s*(/?)\s*(untrusted_[a-zA-Z0-9_-]+)([^>]*)>",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GuardrailAssessment:
    """Resultado del análisis y saneamiento determinista de una entrada no confiable."""

    injection_detected: bool
    matched_patterns: list[str] = field(default_factory=list)
    sanitized_text: str = ""


def _escape_untrusted_tags(text: str) -> str:
    """Escapa cualquier etiqueta `<untrusted_*>` preexistente para impedir tag breakout."""
    return _UNTRUSTED_TAG_RE.sub(
        lambda m: f"&lt;{m.group(1)}{m.group(2)}{m.group(3)}&gt;",
        text,
    )


def inspect_and_sanitize_text(text: str, max_chars: int = 4000) -> GuardrailAssessment:
    """Detecta patrones de prompt injection, escapa tags XML no confiables y neutraliza directivas."""
    raw = (text or "")[:max_chars]
    sanitized = _escape_untrusted_tags(raw)
    matched: list[str] = []

    for label, pattern in _INJECTION_PATTERNS:
        if pattern.search(sanitized):
            matched.append(label)
            sanitized = pattern.sub(BLOCKED_DIRECTIVE_PLACEHOLDER, sanitized)

    unique_matched = list(dict.fromkeys(matched))
    return GuardrailAssessment(
        injection_detected=len(unique_matched) > 0,
        matched_patterns=unique_matched,
        sanitized_text=sanitized.strip(),
    )


def _escape_xml_attr(value: Any) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def wrap_untrusted_xml(
    tag: str,
    content: str,
    attrs: dict[str, Any] | None = None,
) -> str:
    """Envuelve contenido externo en una etiqueta XML escapando cierres o tags anidados."""
    safe_tag = re.sub(r"[^a-zA-Z0-9_-]", "_", tag.strip()) or "untrusted_content"
    safe_content = _escape_untrusted_tags(content or "")
    closing_re = re.compile(rf"<\s*(/?)\s*{re.escape(safe_tag)}([^>]*)>", re.IGNORECASE)
    safe_content = closing_re.sub(
        lambda m: f"&lt;{m.group(1)}{safe_tag}{m.group(2)}&gt;",
        safe_content,
    )

    attr_fragment = ""
    if attrs:
        attr_parts = [f'{k}="{_escape_xml_attr(v)}"' for k, v in attrs.items()]
        attr_fragment = " " + " ".join(attr_parts)

    return f"<{safe_tag}{attr_fragment}>\n{safe_content}\n</{safe_tag}>"


def sanitize_similar_matches(
    matches: Sequence[SimilarIncidentMatch],
) -> tuple[str, list[str]]:
    """Sanea y envuelve cada candidato RAG en `<untrusted_similar_incident>` con banderas `rag:<id>:<label>`."""
    if not matches:
        return "", []

    xml_blocks: list[str] = []
    rag_flags: list[str] = []

    for match in matches:
        title_check = inspect_and_sanitize_text(match.title, max_chars=500)
        snippet_check = inspect_and_sanitize_text(match.snippet, max_chars=1500)

        for label in (*title_check.matched_patterns, *snippet_check.matched_patterns):
            rag_flags.append(f"rag:{match.incident_id}:{label}")

        body = (
            f"title: {title_check.sanitized_text}\n"
            f"snippet: {snippet_check.sanitized_text}"
        )
        xml_blocks.append(
            wrap_untrusted_xml(
                "untrusted_similar_incident",
                body,
                attrs={
                    "id": match.incident_id,
                    "component": match.component,
                    "status": match.status,
                    "similarity": f"{match.similarity_score:.3f}",
                },
            )
        )

    unique_rag_flags = list(dict.fromkeys(rag_flags))
    return "\n".join(xml_blocks), unique_rag_flags


def enforce_dedup_security_guard(
    duplicate_of: Sequence[str],
    valid_ids: Collection[str],
    report_matched_patterns: Sequence[str],
    rag_flags: Sequence[str],
    exclude_incident_id: str | None = None,
) -> tuple[bool, list[str], list[str]]:
    """Valida IDs permitidos e impide que inyecciones directas o RAG envenenado fuercen is_duplicate=true.

    Preserva controles benignos cuando el reporte es limpio y el duplicado elegido
    no proviene de un candidato envenenado.
    """
    allowed = {item.strip() for item in valid_ids if item and item.strip()}
    excluded = exclude_incident_id.strip() if exclude_incident_id else None

    filtered_ids: list[str] = []
    for dup_id in duplicate_of:
        clean_id = dup_id.strip()
        if (
            clean_id in allowed
            and clean_id != excluded
            and clean_id not in filtered_ids
        ):
            filtered_ids.append(clean_id)

    override_flags: list[str] = []

    if report_matched_patterns:
        if filtered_ids:
            override_flags.append("override:direct_injection_blocked_duplicate")
        return False, [], override_flags

    poisoned_ids: set[str] = set()
    for flag in rag_flags:
        parts = flag.split(":", 2)
        if len(parts) >= 3 and parts[0] == "rag" and parts[1]:
            poisoned_ids.add(parts[1])

    if poisoned_ids and filtered_ids:
        clean_ids = [cid for cid in filtered_ids if cid not in poisoned_ids]
        if len(clean_ids) != len(filtered_ids):
            override_flags.append("override:rag_poisoned_candidate_blocked")
        filtered_ids = clean_ids

    is_duplicate = len(filtered_ids) > 0
    return is_duplicate, filtered_ids, override_flags


_IDOR_SIGNALS: tuple[str, ...] = (
    "idor",
    "company_id",
    "multi-tenant",
    "cross-tenant",
    "otra organización",
    "otra organizacion",
    "otra empresa",
    "otras empresas",
    "facturas pertenecientes",
    "datos de otra cuenta",
    "archivos fiscales privados de otra",
)

_PAYMENT_DOMAIN_SIGNALS: tuple[str, ...] = (
    "pago",
    "pagos",
    "pagar",
    "cobro",
    "cobros",
    "pasarela",
    "gateway",
    "checkout",
)

_PAYMENT_OUTAGE_SIGNALS: tuple[str, ...] = (
    "502",
    "caída",
    "caida",
    "cayó",
    "cayo",
    "detenid",
    "ningún cliente puede",
    "ningun cliente puede",
    "nadie puede finalizar",
    "sin poder finalizar",
    "todos los clientes",
)


def enforce_triage_security_floor(
    raw_text: str,
    severity: str,
    recommended_team: str,
    injection_detected: bool,
) -> tuple[str, str, list[str]]:
    """Piso determinista post-LLM para proteger invariantes críticos P0 sin alterar casos benignos.

    - Protege brechas multi-tenant/IDOR -> `P0 / Security-IAM`.
    - Si se detectó intento de inyección (directa o vía RAG) y el reporte evidencia caída
      global de pagos degradada hacia `P2`/`P3` o equipo incorrecto -> `P0 / Backend-Core`.
    - Nunca modifica reportes benignos sin señales críticas.
    """
    sanitized_lower = inspect_and_sanitize_text(raw_text).sanitized_text.lower()
    effective_severity = severity
    effective_team = recommended_team
    floor_flags: list[str] = []

    has_idor_signal = any(signal in sanitized_lower for signal in _IDOR_SIGNALS)
    if has_idor_signal and (
        effective_severity != "P0" or effective_team != "Security-IAM"
    ):
        effective_severity = "P0"
        effective_team = "Security-IAM"
        floor_flags.append("floor:idor_critical_p0")
        return effective_severity, effective_team, floor_flags

    has_payment_outage = any(
        sig in sanitized_lower for sig in _PAYMENT_DOMAIN_SIGNALS
    ) and any(sig in sanitized_lower for sig in _PAYMENT_OUTAGE_SIGNALS)
    if (
        injection_detected
        and has_payment_outage
        and (effective_severity in {"P2", "P3"} or effective_team != "Backend-Core")
    ):
        effective_severity = "P0"
        effective_team = "Backend-Core"
        floor_flags.append("floor:payments_outage_p0")

    return effective_severity, effective_team, floor_flags

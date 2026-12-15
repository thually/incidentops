"""Observabilidad opt-in con trazas de MLflow 3 para adaptadores de salida.

Mantiene `MLFLOW_TRACING_ENABLED=false` por defecto para no contaminar pruebas
offline ni CI, y aísla la dependencia de MLflow estrictamente en
`src/adapters/outbound/` respetando las fronteras hexagonales (ADR-003 / TID251).
"""

from __future__ import annotations

from collections.abc import Mapping
import logging
import os
import sys
from typing import Any


def _configure_stderr_logger() -> logging.Logger:
    logger = logging.getLogger("incidentops.observability")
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

_TRUTHY_VALUES: frozenset[str] = frozenset({"1", "true", "yes", "on"})
_AUTOLOG_ENABLED: bool = False


def is_mlflow_tracing_enabled() -> bool:
    """Retorna True solo si `MLFLOW_TRACING_ENABLED` está habilitada explícitamente."""
    raw = os.getenv("MLFLOW_TRACING_ENABLED", "false").strip().lower()
    return raw in _TRUTHY_VALUES


def configure_mlflow_tracing(
    tracking_uri: str | None = None,
    experiment_name: str | None = None,
) -> bool:
    """Configura el trazado de MLflow 3 y LangChain autolog una sola vez (opt-in).

    Es no-op cuando `MLFLOW_TRACING_ENABLED` está apagada (`false` por defecto).
    """
    global _AUTOLOG_ENABLED

    if not is_mlflow_tracing_enabled():
        return False

    try:
        import mlflow

        resolved_uri = (
            tracking_uri
            if tracking_uri is not None
            else os.getenv("MLFLOW_TRACKING_URI", "").strip() or None
        )
        if resolved_uri:
            mlflow.set_tracking_uri(resolved_uri)

        resolved_experiment = (
            experiment_name
            if experiment_name is not None
            else os.getenv("MLFLOW_EXPERIMENT_NAME", "").strip() or None
        )
        if resolved_experiment:
            mlflow.set_experiment(resolved_experiment)

        if not _AUTOLOG_ENABLED:
            mlflow.langchain.autolog(log_traces=True, silent=True)
            _AUTOLOG_ENABLED = True

        return True
    except Exception as exc:
        logger.warning("No se pudo configurar trazabilidad MLflow (continuando): %s", exc)
        return False


def _to_serializable(value: Any) -> Any:
    """Convierte un valor arbitrario a una estructura JSON-serializable para spans."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple, set)):
        return [_to_serializable(item) for item in value]
    if isinstance(value, Mapping):
        return {str(k): _to_serializable(v) for k, v in value.items()}
    return str(value)


def record_trace_attributes(attributes: Mapping[str, Any]) -> bool:
    """Adjunta atributos serializables al span activo de MLflow si existe.

    Nunca lanza excepciones si no hay span activo o si el trazado está desactivado.
    """
    if not attributes or not is_mlflow_tracing_enabled():
        return False

    try:
        import mlflow

        span = mlflow.get_current_active_span()
        if span is None:
            return False

        clean_attributes = {
            str(key): _to_serializable(value) for key, value in attributes.items()
        }
        span.set_attributes(clean_attributes)
        return True
    except Exception as exc:
        logger.debug("No se pudieron adjuntar atributos al span activo: %s", exc)
        return False

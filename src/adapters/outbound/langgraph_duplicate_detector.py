"""Adaptadores secundarios de detección de duplicados (heurístico y LangGraph)."""

import logging
import os
import sys
from typing import Any, Literal, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from src.application.ports import IncidentRepositoryPort, IncidentSemanticSearchPort
from src.domain.models import DuplicateDetectionResult, SimilarIncidentMatch


def _configure_stderr_logger() -> logging.Logger:
    logger = logging.getLogger("incidentops.langgraph.duplicates")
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


class _DuplicateVerificationOutput(BaseModel):
    """Esquema estructurado interno para la verificación LLM de duplicados."""

    is_duplicate: bool = Field(
        description=(
            "True si el incidente nuevo corresponde a la misma falla o causa raíz "
            "probable que al menos uno de los incidentes candidatos abiertos."
        )
    )
    duplicate_of: list[str] = Field(
        default_factory=list,
        description=(
            "Lista exacta de incident_id tomados exclusivamente de los candidatos "
            "entregados que son duplicados reales. Vacía si no hay duplicados."
        ),
    )
    rationale: str = Field(
        description=(
            "Explicación técnica concisa de por qué los incidentes coinciden o por "
            "qué se descartan falsos positivos aunque pertenezcan al mismo componente."
        )
    )


class DuplicateDetectionState(TypedDict, total=False):
    """Estado tipado del StateGraph de detección de duplicados."""

    incident_id: str
    title: str
    raw_text: str
    duplicate_group_key: str
    candidates: list[SimilarIncidentMatch]
    candidate_ids: list[str]
    retrieval_error: str | None
    verification_error: str | None
    is_duplicate: bool
    duplicate_of: list[str]
    strategy: str
    rationale: str


class HeuristicDuplicateDetector:
    """Implementa DuplicateDetectorPort usando la búsqueda clásica por duplicate_group_key."""

    def __init__(self, repository: IncidentRepositoryPort) -> None:
        self._repository = repository

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        """Detecta duplicados abiertos mediante coincidencia exacta de duplicate_group_key."""
        del title, raw_text
        existing = self._repository.find_open_duplicates(duplicate_group_key)
        duplicate_of = [
            item.incident_id
            for item in existing
            if item.incident_id != incident_id
        ]
        is_duplicate = len(duplicate_of) > 0
        rationale = (
            f"Coincidencia heurística exacta por clave '{duplicate_group_key}' "
            f"con {len(duplicate_of)} incidente(s) abierto(s)."
            if is_duplicate
            else f"Sin coincidencias heurísticas abiertas para la clave '{duplicate_group_key}'."
        )
        return DuplicateDetectionResult(
            is_duplicate=is_duplicate,
            duplicate_of=duplicate_of,
            strategy="heuristic",
            rationale=rationale,
            candidate_ids=list(duplicate_of),
        )


class LangGraphDuplicateDetector:
    """Agente LangGraph (StateGraph) para detección semántica de duplicados con fallback."""

    DEFAULT_MODEL = "gemini-3.5-flash-lite"
    PLACEHOLDER_API_KEYS = frozenset({"", "tu_api_key_de_google_ai_studio"})

    def __init__(
        self,
        semantic_store: IncidentSemanticSearchPort,
        repository: IncidentRepositoryPort,
        llm: Any | None = None,
        model_name: str | None = None,
        api_key: str | None = None,
        min_similarity: float = 0.50,
        timeout: float = 20.0,
    ) -> None:
        self._semantic_store = semantic_store
        self._heuristic_detector = HeuristicDuplicateDetector(repository=repository)
        self._llm = llm
        self._model_name = model_name or os.getenv("GEMINI_MODEL", self.DEFAULT_MODEL)
        self._api_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        self._min_similarity = min_similarity
        self._timeout = timeout
        self._graph = self._build_graph()

    def _get_llm(self) -> Any:
        if self._llm is not None:
            return self._llm

        api_key = (self._api_key or os.getenv("GEMINI_API_KEY", "")).strip()
        if api_key in self.PLACEHOLDER_API_KEYS:
            raise ValueError("GEMINI_API_KEY no configurada para verificación LLM.")

        self._llm = ChatGoogleGenerativeAI(
            model=self._model_name,
            google_api_key=api_key,
            temperature=0.0,
            timeout=self._timeout,
            max_retries=1,
        )
        return self._llm

    def _retrieve_candidates(
        self, state: DuplicateDetectionState
    ) -> DuplicateDetectionState:
        query_text = f"{state['title']}\n{state['raw_text']}"
        try:
            candidates = self._semantic_store.search_similar(
                query_text,
                limit=5,
                only_open=True,
                exclude_incident_id=state["incident_id"],
                min_similarity=self._min_similarity,
            )
        except Exception as exc:
            logger.warning("Error en búsqueda semántica de candidatos: %s", exc)
            return {
                "candidates": [],
                "candidate_ids": [],
                "retrieval_error": str(exc),
            }

        candidate_ids = [item.incident_id for item in candidates]
        if not candidates:
            return {
                "candidates": [],
                "candidate_ids": [],
                "retrieval_error": None,
                "is_duplicate": False,
                "duplicate_of": [],
                "strategy": "semantic_short_circuit",
                "rationale": (
                    "No se encontraron incidentes abiertos semánticamente similares "
                    f"(umbral >= {self._min_similarity:.2f}); se omitió la llamada al LLM."
                ),
            }

        return {
            "candidates": candidates,
            "candidate_ids": candidate_ids,
            "retrieval_error": None,
        }

    @staticmethod
    def _route_after_retrieval(
        state: DuplicateDetectionState,
    ) -> Literal["fallback_heuristic", "verify_duplicates", "__end__"]:
        if state.get("retrieval_error"):
            return "fallback_heuristic"
        if len(state.get("candidates", [])) == 0:
            return END
        return "verify_duplicates"

    @staticmethod
    def _build_verification_messages(
        state: DuplicateDetectionState,
    ) -> list[SystemMessage | HumanMessage]:
        candidates_lines: list[str] = []
        for idx, cand in enumerate(state.get("candidates", []), start=1):
            candidates_lines.append(
                f"{idx}. incident_id={cand.incident_id} | component={cand.component} | "
                f"status={cand.status} | similarity={cand.similarity_score:.3f} | "
                f"title={cand.title} | snippet={cand.snippet}"
            )

        system_prompt = (
            "Eres un ingeniero SRE experto en gestión de incidentes. Tu tarea es "
            "determinar si un incidente nuevo es duplicado de uno o más incidentes "
            "abiertos candidatos recuperados por búsqueda semántica.\n"
            "Reglas estrictas:\n"
            "1. Marca como duplicado ÚNICAMENTE si describen la misma falla operativa "
            "o causa raíz probable (aunque usen palabras distintas, p. ej. error 502 "
            "en gateway de pagos vs. clientes incapaces de completar compras con tarjeta).\n"
            "2. Rechaza falsos positivos: dos incidentes del mismo componente pero con "
            "síntomas o causas distintas (p. ej. lentitud en dashboard vs. fuga IDOR en "
            "reporte PDF) NO son duplicados.\n"
            "3. En `duplicate_of` solo puedes incluir `incident_id` exactos de la lista "
            "de candidatos provista. Nunca inventes identificadores."
        )
        human_prompt = (
            f"Incidente nuevo:\n"
            f"- incident_id: {state['incident_id']}\n"
            f"- title: {state['title']}\n"
            f"- raw_text: {state['raw_text']}\n\n"
            f"Incidentes abiertos candidatos:\n"
            + "\n".join(candidates_lines)
        )
        return [
            SystemMessage(content=system_prompt),
            HumanMessage(content=human_prompt),
        ]

    def _verify_duplicates(
        self, state: DuplicateDetectionState
    ) -> DuplicateDetectionState:
        try:
            llm = self._get_llm()
            structured_llm = llm.with_structured_output(_DuplicateVerificationOutput)
            messages = self._build_verification_messages(state)
            raw_decision = structured_llm.invoke(messages)
            decision = (
                raw_decision
                if isinstance(raw_decision, _DuplicateVerificationOutput)
                else _DuplicateVerificationOutput.model_validate(raw_decision)
            )
        except Exception as exc:
            logger.warning(
                "Fallo en verificación LLM de duplicados; activando fallback heurístico: %s",
                exc,
            )
            return {"verification_error": str(exc)}

        allowed_ids = set(state.get("candidate_ids", []))
        verified_ids: list[str] = []
        for dup_id in decision.duplicate_of:
            clean_id = dup_id.strip()
            if (
                clean_id in allowed_ids
                and clean_id != state["incident_id"]
                and clean_id not in verified_ids
            ):
                verified_ids.append(clean_id)

        is_duplicate = len(verified_ids) > 0
        return {
            "verification_error": None,
            "is_duplicate": is_duplicate,
            "duplicate_of": verified_ids,
            "strategy": "langgraph_semantic",
            "rationale": decision.rationale.strip()
            or (
                "Verificación semántica LLM completada."
                if is_duplicate
                else "Verificación semántica LLM descartó duplicados entre los candidatos."
            ),
        }

    @staticmethod
    def _route_after_verification(
        state: DuplicateDetectionState,
    ) -> Literal["fallback_heuristic", "__end__"]:
        if state.get("verification_error"):
            return "fallback_heuristic"
        return END

    def _fallback_heuristic(
        self, state: DuplicateDetectionState
    ) -> DuplicateDetectionState:
        heuristic = self._heuristic_detector.detect_open_duplicates(
            incident_id=state["incident_id"],
            title=state["title"],
            raw_text=state["raw_text"],
            duplicate_group_key=state["duplicate_group_key"],
        )
        reason = state.get("retrieval_error") or state.get("verification_error") or "fallback"
        merged_candidates = list(
            dict.fromkeys([*state.get("candidate_ids", []), *heuristic.candidate_ids])
        )
        return {
            "is_duplicate": heuristic.is_duplicate,
            "duplicate_of": heuristic.duplicate_of,
            "candidate_ids": merged_candidates,
            "strategy": "heuristic_fallback",
            "rationale": f"{heuristic.rationale} (Fallback activado: {reason})",
        }

    def _build_graph(self) -> Any:
        builder = StateGraph(DuplicateDetectionState)
        builder.add_node("retrieve_candidates", self._retrieve_candidates)
        builder.add_node("verify_duplicates", self._verify_duplicates)
        builder.add_node("fallback_heuristic", self._fallback_heuristic)

        builder.add_edge(START, "retrieve_candidates")
        builder.add_conditional_edges(
            "retrieve_candidates",
            self._route_after_retrieval,
            {
                "fallback_heuristic": "fallback_heuristic",
                "verify_duplicates": "verify_duplicates",
                END: END,
            },
        )
        builder.add_conditional_edges(
            "verify_duplicates",
            self._route_after_verification,
            {
                "fallback_heuristic": "fallback_heuristic",
                END: END,
            },
        )
        builder.add_edge("fallback_heuristic", END)
        return builder.compile()

    def detect_open_duplicates(
        self,
        incident_id: str,
        title: str,
        raw_text: str,
        duplicate_group_key: str,
    ) -> DuplicateDetectionResult:
        """Ejecuta el grafo LangGraph para detectar duplicados abiertos."""
        final_state: DuplicateDetectionState = self._graph.invoke(
            {
                "incident_id": incident_id,
                "title": title,
                "raw_text": raw_text,
                "duplicate_group_key": duplicate_group_key,
            }
        )
        return DuplicateDetectionResult(
            is_duplicate=bool(final_state.get("is_duplicate", False)),
            duplicate_of=list(final_state.get("duplicate_of", [])),
            strategy=str(final_state.get("strategy", "heuristic_fallback")),
            rationale=str(final_state.get("rationale", "")),
            candidate_ids=list(final_state.get("candidate_ids", [])),
        )

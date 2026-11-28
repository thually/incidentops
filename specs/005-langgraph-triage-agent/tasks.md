# Tasks: Triaje Agéntico con Recuperación Semántica y Respaldo Determinista

**Input**: Design documents from `specs/005-langgraph-triage-agent/`
**Prerequisites**: `spec.md` (Clarified), `plan.md` (Complete), `ADR-005`, `.specify/memory/constitution.md` (v1.2.0)

---

## Phase 1: Domain Layer (Pure Models)

- [x] T001 Extend `TriageResult` in `src/domain/models.py` with `strategy: str = "heuristic"` and `similar_incident_ids: tuple[str, ...] = ()` preserving full backward compatibility.

---

## Phase 2: Application Layer (Ports & Use Cases)

- [x] T002 Define `@runtime_checkable` `TriageClassifierPort` (`classify(incident_id: str, raw_text: str) -> TriageResult`) in `src/application/ports.py`.
- [x] T003 Update `IncidentCreationResult` (`+triage_strategy: str = "heuristic"`, `+similar_incident_ids: List[str]`) and `IncidentService` (`+triage_classifier: Optional[TriageClassifierPort] = None`) in `src/application/services.py` so both `triage_incident` and `create_incident` validate inputs first and delegate to `triage_classifier` when injected (or `classify_incident_report` when `None`).

---

## Phase 3: Outbound Adapters (LangGraph Triage Agent & Factory)

- [x] T004 Implement `RuleBasedTriageClassifier` and `LangGraphTriageAgent` (`StateGraph` with `retrieve_similar_incidents`, `reason_triage`, conditional router, and `fallback_rule_based`, stderr-only logging, literal validation, and `only_open=False, limit=3, min_similarity=0.45`) in `src/adapters/outbound/langgraph_triage_agent.py`.
- [x] T005 Update `create_incident_service()` in `src/adapters/outbound/factory.py` to inject `LangGraphTriageAgent` when a valid `GEMINI_API_KEY` is present and `RuleBasedTriageClassifier(strategy="heuristic_fallback")` when missing.

---

## Phase 4: Inbound Adapters (REST, CLI, MCP Parity)

- [x] T006 Update `TriageResponse` (`+strategy`, `+similar_incident_ids`) and `IncidentCreatedResponse` (`+triage_strategy`, `+similar_incident_ids`) in `src/adapters/inbound/api/schemas.py`.
- [x] T007 Update `create_app()` in `src/adapters/inbound/api/app.py` to accept optional `service: Optional[IncidentService] = None` while preserving existing `repository` behavior.
- [x] T008 Update `triage_command` and `create_command` in `src/adapters/inbound/cli.py` to use `create_incident_service()` (with optional test override `configure_service()`) ensuring parity of `strategy` / `triage_strategy` and `similar_incident_ids`.
- [x] T009 Update `src/adapters/inbound/mcp_server.py` docstrings (`triage_incident`, `create_incident` and server instructions) to document `strategy` / `triage_strategy`, `similar_incident_ids`, semantic historical retrieval, and deterministic fallback behavior.

---

## Phase 5: Offline BDD Acceptance Tests (100% Offline)

- [x] T010 Create `tests/test_spec_005_triage_agent.py` with in-memory cosine `IncidentSemanticSearchPort` double and deterministic fake LLM covering all 5 BDD scenarios:
  - Scenario 1: Paraphrased checkout outage (`P0`, `payments-gateway`, `Backend-Core`, `strategy="langgraph_agent"`).
  - Scenario 2: Enrichment with up to 3 historical similar incidents (open & resolved) + resilience when semantic store is empty or fails.
  - Scenario 3: Automatic deterministic fallback on LLM error, missing `GEMINI_API_KEY`, or invalid `SeverityLevel`/`TeamName` literal (`strategy="heuristic_fallback"`).
  - Scenario 4: Early rejection of empty/whitespace inputs in REST (`422`), CLI (`exit 1`), and MCP (`ValueError`) with 0 calls to agent or semantic store.
  - Scenario 5: Multi-adapter parity across REST `POST /api/v1/incidents/triage`, CLI `triage`, MCP `triage_incident`, and MCP `create_incident` + `factory.create_incident_service()` wiring verification.

---

## Phase 6: Quality Gates & Verification

- [x] T011 Run `uv run ruff check src/` and verify 0 hexagonal boundary or lint errors.
- [x] T012 Run `uv run pytest -v` and verify 100% of existing + new Feature 005 BDD tests pass.

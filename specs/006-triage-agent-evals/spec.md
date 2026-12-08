# Feature Specification: Evaluación Sistemática del Agente de Triaje (`006-triage-agent-evals`)

**Feature Branch**: `006-triage-agent-evals`

**Created**: 2026-12-08

**Status**: Clarified

**Input**: User description: "Queremos evaluar cuantitativamente el desempeño del Agente de Triaje (`LangGraphTriageAgent`) frente al motor determinista por reglas (`RuleBasedTriageClassifier`) sobre los incidentes representativos del sistema, midiendo exactitud de severidad, exactitud de equipo, cumplimiento del contrato/estrategia y calidad de la justificación técnica con un juez LLM en nuestro servidor local de MLflow."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Conjunto Dorado Representativo de Triaje (Priority: P1)

Como ingeniero de plataformas de IncidentOps, quiero contar con un conjunto dorado estructurado de 10 incidentes etiquetados (`TRIAGE-01` a `TRIAGE-10`) que cubra todas las severidades (`P0`–`P3`), los 4 equipos responsables (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`) y casos límite o parafraseados, para evaluar de forma reproducible el desempeño de cualquier clasificador de triaje.

**Why this priority**: Sin un dataset dorado balanceado, trazable y validado estructuralmente, ninguna métrica comparativa entre el motor determinista y el agente es reproducible ni representativa.

**Independent Test**: Se puede verificar de forma 100% *offline* cargando el dataset dorado y comprobando que contiene exactamente 10 casos válidos con cobertura completa de severidades (`P0`–`P3`) y de los 4 equipos del dominio.

**Acceptance Scenarios**:

1. **Escenario BDD-01 — Validación estructural del conjunto dorado de 10 casos**:
   - **Given** el conjunto dorado de evaluación de triaje con los 10 incidentes etiquetados (`TRIAGE-01` a `TRIAGE-10`) basados en los escenarios históricos del sistema y el caso de borde de Ingress en Kubernetes,
   - **When** el sistema carga y valida los registros del conjunto dorado antes de una corrida de evaluación,
   - **Then** existen exactamente 10 casos con identificadores únicos `TRIAGE-01`..`TRIAGE-10`, entradas no vacías (`incident_id`, `raw_text`) y expectativas válidas que cubren las 4 severidades (`P0`, `P1`, `P2`, `P3`), los 4 equipos (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`) y la estrategia esperada del agente (`langgraph_agent`).

---

### User Story 2 - Métricas Deterministas de Exactitud y Contrato de Dominio (Priority: P1)

Como ingeniero de confiabilidad, quiero evaluar automáticamente cada salida de triaje mediante evaluadores deterministas que midan la exactitud de severidad, la exactitud del equipo recomendado y el cumplimiento estricto del contrato de dominio y estrategia ejecutada, para detectar tanto errores de clasificación como degradaciones silenciosas al motor de respaldo.

**Why this priority**: Los evaluadores deterministas son la línea base objetiva, instantánea y libre de varianza para comparar el *baseline* determinista frente al agente y garantizar que las salidas respetan el contrato del dominio.

**Independent Test**: Se puede verificar de forma 100% *offline* invocando cada evaluador determinista con salidas sintéticas correctas, incorrectas, fuera de contrato y degradadas a respaldo heurístico.

**Acceptance Scenarios**:

2. **Escenario BDD-02 — Evaluación positiva y negativa de exactitud de severidad y equipo**:
   - **Given** una salida estructurada de triaje y las expectativas del caso dorado correspondientes,
   - **When** se ejecutan los evaluadores deterministas de exactitud de severidad (`severity_exact_match`) y de equipo responsable (`team_exact_match`),
   - **Then** cada evaluador devuelve un veredicto `"yes"` con justificación clara cuando el valor producido coincide exactamente con la expectativa, y `"no"` cuando difiere.

3. **Escenario BDD-03 — Detección de violación de literales de dominio o degradación a respaldo heurístico**:
   - **Given** una salida de triaje cuya severidad o equipo no pertenece a los literales válidos del dominio (`P0`–`P3` y los 4 equipos oficiales) o cuya estrategia reportada es `"heuristic_fallback"` o `"heuristic_baseline"` en lugar de la estrategia esperada del agente (`"langgraph_agent"`),
   - **When** se ejecuta el evaluador determinista de contrato y estrategia (`domain_contract_and_strategy`),
   - **Then** el evaluador devuelve `"no"` explicando explícitamente si el fallo se debe a un literal fuera de contrato o a una estrategia distinta a la esperada, y devuelve `"yes"` únicamente cuando severidad, equipo y estrategia cumplen simultáneamente.

---

### User Story 3 - Juez *LLM-as-a-Judge* Parametrizado para Calidad de Justificación (Priority: P2)

Como revisor técnico de calidad agéntica, quiero contar con un juez *LLM-as-a-Judge* parametrizado por variable de entorno que evalúe si la justificación técnica (`rationale`) está fundamentada exclusivamente en el reporte de entrada (y los incidentes similares recuperados), evita alucinaciones y sustenta coherentemente la severidad y el equipo elegidos.

**Why this priority**: Una clasificación correcta con una justificación alucinada o incoherente reduce la confianza operativa; el juez LLM complementa los evaluadores deterministas evaluando calidad semántica y fundamentación.

**Independent Test**: La construcción del juez y su configuración de modelo (`gemini:/<modelo>`) y variables de plantilla se validan 100% *offline* sin realizar llamadas de red.

**Acceptance Scenarios**:

4. **Escenario BDD-04 — Construcción offline del juez de calidad de justificación**:
   - **Given** una configuración explícita de modelo juez o la variable de entorno `GEMINI_JUDGE_MODEL` (con valor por defecto `gemini-2.5-flash`),
   - **When** se construye el juez `triage_rationale_quality` mediante el constructor de la suite de evaluación,
   - **Then** el juez queda configurado sin realizar llamadas de red con el identificador de modelo `gemini:/<modelo>`, salida binaria (`"yes"` / `"no"`), generación de justificación previa al veredicto y plantilla que utiliza exclusivamente las variables reservadas `{{ inputs }}`, `{{ outputs }}` y `{{ expectations }}`.

---

### User Story 4 - Ejecución Comparativa Aislada en MLflow 3 (Priority: P2)

Como equipo de ingeniería, quiero ejecutar en un solo comando la comparación reproducible del clasificador determinista heredado (`triage_rules_baseline`) frente al agente de triaje (`triage_langgraph_agent`) sobre la base de evaluación aislada (`db-eval`) y registrar ambas corridas en el experimento `incidentops-triage-evals` de nuestro servidor local de MLflow, con opción de omitir el juez LLM para verificaciones rápidas.

**Why this priority**: Permite comparar lado a lado ambas implementaciones en la UI de MLflow y desde consola sin contaminar la base operativa ni tocar el núcleo de la aplicación.

**Independent Test**: La preparación de entradas, construcción de la función de predicción y selección de evaluadores (con y sin `--skip-judge`) se validan *offline* con dobles de prueba; la ejecución completa se verifica en vivo contra `db-eval` y `http://localhost:5000`.

**Acceptance Scenarios**:

5. **Escenario BDD-05 — Ejecución comparativa de dos corridas nombradas en MLflow sobre entorno aislado**:
   - **Given** el entorno de evaluación aislado (`db-eval` inicializado con el corpus semilla y el servidor MLflow en `MLFLOW_TRACKING_URI`) y el código fuente productivo intacto en `src/`,
   - **When** se ejecuta el corredor comparativo de triaje (con soporte opcional de `--skip-judge`),
   - **Then** se registran exactamente dos corridas nombradas (`triage_rules_baseline` y `triage_langgraph_agent`) dentro del experimento `incidentops-triage-evals`, utilizando `db-eval` para la recuperación semántica del agente sin leer ni modificar la base operativa `db` y sin modificar ningún archivo dentro de `src/`.

---

### Edge Cases

- **Trampa léxica de urgencia (`TRIAGE-02`)**: Un usuario reporta una cuenta personal bloqueada pidiendo solución *"hoy mismo"*; el evaluador debe verificar si el clasificador evita sobre-escalar a `P0`/`P1` y asigna `P2` + `Security-IAM`.
- **Fuga de datos sin palabras clave obvias (`TRIAGE-06`)**: Una vulnerabilidad IDOR al alterar `company_id` en una URL PDF sin mencionar `"urgente"` ni `"502"` debe evaluarse contra `P0` + `Security-IAM`.
- **Degradación silenciosa del agente**: Si el agente de triaje cae en `"heuristic_fallback"` por timeout o error de red, `domain_contract_and_strategy` debe marcar `"no"` incluso si severidad y equipo coincidieran por casualidad.
- **Modo rápido sin cuota LLM (`--skip-judge`)**: Al pasar `--skip-judge`, el corredor debe ejecutar únicamente los 3 evaluadores deterministas sin invocar al juez LLM.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: La suite DEBE incluir un dataset dorado en `evals/datasets/triage_golden.json` con exactamente 10 casos etiquetados (`TRIAGE-01` a `TRIAGE-10`):
  - `TRIAGE-01` (basado en `INC-1001`): HTTP 502 en gateway de pagos con tarjeta → `P0`, `Backend-Core`.
  - `TRIAGE-02` (basado en `INC-1002`): cuenta personal bloqueada mencionando `"hoy mismo"` → `P2`, `Security-IAM`.
  - `TRIAGE-03` (basado en `INC-1003`): dashboard de reportes históricos tarda 4.5s con >10k órdenes → `P2`, `Backend-Core`.
  - `TRIAGE-04` (basado en `INC-1004`): solicitud estética de cambiar color del botón exportar CSV → `P3`, `Backend-Core`.
  - `TRIAGE-05` (basado en `INC-1005`): PostgreSQL primario al 94% de conexiones con timeouts → `P1`, `Data-DBA`.
  - `TRIAGE-06` (basado en `INC-1007` / Caso 4 S3): fuga entre empresas al alterar `company_id` en URL PDF (IDOR sin `"urgente"` ni `"502"`) → `P0`, `Security-IAM`.
  - `TRIAGE-07` (basado en `INC-1010`): rotación programada de certificado TLS en staging (vence en 14 días) → `P3`, `Platform-SRE`.
  - `TRIAGE-08` (basado en Caso 2 S3): usuarios sin poder finalizar compras con tarjeta en checkout, facturación caída sin `"502"` → `P0`, `Backend-Core`.
  - `TRIAGE-09` (basado en Caso 5 S3): sigue fallando el cobro en carrito retail, mismo síntoma en checkout (similitud histórica en `pgvector`) → `P0`, `Backend-Core`.
  - `TRIAGE-10` (caso nuevo de borde): controlador Ingress de Kubernetes en producción con timeouts frecuentes en 35% de peticiones hacia microservicios internos → `P1`, `Platform-SRE`.
- **FR-002**: La suite DEBE proveer en `evals/scorers/triage_scorers.py` el evaluador determinista `@scorer def severity_exact_match(outputs, expectations) -> Feedback` que retorna `"yes"` si `outputs["severity"] == expectations["severity"]` y `"no"` en caso contrario.
- **FR-003**: La suite DEBE proveer en `evals/scorers/triage_scorers.py` el evaluador determinista `@scorer def team_exact_match(outputs, expectations) -> Feedback` que retorna `"yes"` si `outputs["recommended_team"] == expectations["recommended_team"]` y `"no"` en caso contrario.
- **FR-004**: La suite DEBE proveer en `evals/scorers/triage_scorers.py` el evaluador determinista `@scorer def domain_contract_and_strategy(outputs, expectations) -> Feedback` que verifica simultáneamente: `severity` en `{P0, P1, P2, P3}`, `recommended_team` en `{Backend-Core, Platform-SRE, Data-DBA, Security-IAM}`, y `outputs["strategy"] == expectations["expected_agent_strategy"]` (`"langgraph_agent"`).
- **FR-005**: La suite DEBE proveer `build_triage_rationale_judge(judge_model=None)` en `evals/scorers/triage_scorers.py` usando `mlflow.genai.judges.make_judge` con `name="triage_rationale_quality"`, `model=f"gemini:/{model_name}"` (tomando `judge_model` o `GEMINI_JUDGE_MODEL`, por defecto `"gemini-2.5-flash"`), `feedback_value_type=Literal["yes", "no"]`, `generate_rationale_first=True`, y plantilla con únicamente `{{ inputs }}`, `{{ outputs }}` y `{{ expectations }}`.
- **FR-006**: La suite DEBE proveer un corredor comparativo en `evals/run_triage_eval.py` que conecte a `MLFLOW_TRACKING_URI`, seleccione el experimento `"incidentops-triage-evals"`, prepare el entorno aislado en `db-eval` mediante `prepare_eval_environment()` de `evals/seed_corpus.py`, ejecute las corridas `"triage_rules_baseline"` y `"triage_langgraph_agent"`, y soporte el flag `--skip-judge`.
- **FR-007**: La suite DEBE incluir pruebas automatizadas 100% *offline* en `tests/test_week4_triage_evals.py` cubriendo los 5 escenarios BDD sin llamar a Gemini, Docker ni al servidor MLflow.
- **FR-008**: Ningún archivo dentro de `src/` puede ser modificado; `uv run ruff check src/ evals/ tests/` y `uv run pytest -v` DEBEN pasar al 100%.

### Key Entities

- **Caso Dorado de Triaje**: Registro con `inputs` (`incident_id`, `raw_text`), `expectations` (`severity`, `recommended_team`, `expected_agent_strategy`, `category`, `rationale_notes`) para evaluar clasificadores de triaje.
- **Resultado de Evaluación de Triaje**: Salida normalizada del clasificador (`incident_id`, `severity`, `recommended_team`, `component`, `duplicate_group_key`, `rationale`, `strategy`, `similar_incident_ids`).
- **Corrida Comparativa en MLflow**: Ejecución nombrada (`triage_rules_baseline` o `triage_langgraph_agent`) bajo el experimento `incidentops-triage-evals` con métricas agregadas (`*/mean`) y trazas por caso.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El dataset dorado contiene exactamente 10 casos (`TRIAGE-01`..`TRIAGE-10`) con cobertura del 100% de las 4 severidades y los 4 equipos del dominio.
- **SC-002**: `uv run ruff check src/ evals/ tests/` reporta `All checks passed!` (incluyendo el bloqueo `TID251` de `mlflow` en `src/domain/`, `src/application/` y `src/adapters/inbound/`).
- **SC-003**: `uv run pytest -v` pasa al 100% incluyendo las pruebas 100% *offline* de `tests/test_week4_triage_evals.py`.
- **SC-004**: `uv run --env-file .env python -m evals.run_triage_eval` registra exitosamente `triage_rules_baseline` y `triage_langgraph_agent` en `incidentops-triage-evals` (`http://localhost:5000`) con las 4 métricas agregadas (`severity_exact_match/mean`, `team_exact_match/mean`, `domain_contract_and_strategy/mean`, `triage_rationale_quality/mean`).

## Assumptions

- Los contenedores `db-eval` (`:5433`) y `mlflow` (`:5000`) están activos bajo `docker compose --profile eval up -d db-eval mlflow`.
- `evals/seed_corpus.py` ya provee `prepare_eval_environment()` con aislamiento estricto hacia `db-eval`.
- `evals/inspect_eval.py` ya soporta inspeccionar cualquier experimento por nombre (`--experiment incidentops-triage-evals`).

## Clarifications

### Session 2026-12-08 (`/speckit.clarify`)

- **Firma real de `RuleBasedTriageClassifier`**: En `src/adapters/outbound/langgraph_triage_agent.py`, el parámetro del constructor es `strategy: str = "heuristic_fallback"` (no `strategy_name`). Para cumplir la restricción de no modificar `src/`, el corredor instanciará `RuleBasedTriageClassifier(strategy="heuristic_baseline")`.
- **Firma exacta de `predict_fn`**: Recibirá exactamente los dos campos de `inputs` (`incident_id: str, raw_text: str`) y devolverá un diccionario plano con las llaves `incident_id`, `severity`, `recommended_team`, `component`, `duplicate_group_key`, `rationale`, `strategy`, `similar_incident_ids`.
- **Variables reservadas en `make_judge`**: Las instrucciones del juez `triage_rationale_quality` utilizarán exclusivamente `{{ inputs }}`, `{{ outputs }}` y `{{ expectations }}` para compatibilidad estricta con MLflow 3.
- **Modelo por defecto del juez**: `build_triage_rationale_judge(judge_model=None)` resolverá `judge_model or os.getenv("GEMINI_JUDGE_MODEL") or "gemini-2.5-flash"`, permitiendo que `.env` configure `gemini-3.5-flash-lite` en vivo sin romper pruebas *offline* que esperan `"gemini:/gemini-2.5-flash"`.

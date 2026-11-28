# IncidentOps

**IncidentOps** es un backend en Python construido bajo **Arquitectura Hexagonal (Puertos y Adaptadores)** y gestionado con [`uv`](https://docs.astral.sh/uv/) para la gestión del ciclo de vida de incidentes, cálculo determinista de **SLA**, búsqueda semántica con **`pgvector`** y agentes **LangGraph + Gemini** con respaldo determinista automático, expuesto con paridad funcional mediante **API REST (FastAPI)**, **CLI (Typer)** y **MCP (`stdio`)**.

---

## Capacidades Principales (Hitos `H001`–`H005`)

- **Núcleo de dominio puro y determinista (`src/domain/`)**: entidades inmutables, cálculo de SLA (`P0` 60 min 24/7, `P1` 240 min 24/7, `P2` 480 min L–V `08:00–18:00`, `P3` 1440 min L–V `08:00–18:00`, escalamiento preventivo continuo al 75% según [`ADR-002`](docs/adr/002-calculo-sla-horario-habil.md)) y motor determinista de reglas (`classify_incident_report`).
- **Arquitectura Hexagonal estricta (`ADR-003`)**: inversión de dependencias auditada estáticamente con Ruff (`TID251`/`TID252`), puertos en `src/application/ports.py` y casos de uso compartidos en `IncidentService`.
- **Persistencia dual sin ORM (`ADR-004`)**: selección automática por `DATABASE_URL` entre SQLite (`sqlite3`) y PostgreSQL + `pgvector` (`psycopg[binary]`, imagen `pgvector/pgvector:pg16`).
- **Búsqueda semántica y detección agéntica de duplicados**: `PgVectorIncidentSemanticStore` (`gemini-embedding-001`, 768 dimensiones, índice HNSW coseno) + `LangGraphDuplicateDetector` (patrón *Retrieve + Verify* con cortocircuito sin LLM y fallback a `HeuristicDuplicateDetector`).
- **Triaje agéntico con respaldo determinista (`ADR-005`)**: `LangGraphTriageAgent` detrás de `TriageClassifierPort`, consultando hasta 3 incidentes históricos similares (`only_open=False`, `min_similarity=0.45`) sin playbooks externos, con degradación automática a `RuleBasedTriageClassifier` (`strategy="heuristic_fallback"`) ante errores, *timeouts*, salidas fuera de catálogo o ausencia de `GEMINI_API_KEY`.
- **Paridad multi-canal**: HTTP REST, CLI y servidor MCP (`stdio`, logging exclusivo a `sys.stderr`).

---

## Estructura del Repositorio

```text
.
├── src/
│   ├── domain/                        # Dominio puro (sin frameworks, BD, LLM ni MCP)
│   │   ├── models.py                  # Incident, SLAEvaluation, TriageResult, SimilarIncidentMatch, DuplicateDetectionResult
│   │   ├── sla_calculator.py          # Política de SLA 24/7 y horario hábil L–V
│   │   ├── triage_rules.py            # Reglas deterministas base y fallback
│   │   └── ruff.toml                  # Fronteras estáticas de importación (TID251)
│   ├── application/                   # Puertos (Protocol) y casos de uso compartidos
│   │   ├── ports.py                   # IncidentRepositoryPort, IncidentSemanticSearchPort, DuplicateDetectorPort, TriageClassifierPort
│   │   ├── services.py                # IncidentService
│   │   └── ruff.toml
│   └── adapters/
│       ├── inbound/                   # Adaptadores primarios
│       │   ├── api/                   # FastAPI (app.py, schemas.py)
│       │   ├── cli.py                 # Typer CLI (triage, create, summary, sla, health)
│       │   ├── mcp_server.py          # Servidor MCP v2 (6 herramientas sobre stdio)
│       │   └── ruff.toml
│       └── outbound/                  # Adaptadores secundarios
│           ├── sqlite_repository.py
│           ├── postgres_repository.py
│           ├── pgvector_semantic_store.py
│           ├── langgraph_duplicate_detector.py
│           ├── langgraph_triage_agent.py
│           └── factory.py             # Composición según DATABASE_URL y GEMINI_API_KEY
├── tests/                             # Suite BDD y pruebas 100% offline (pytest)
├── specs/                             # Especificaciones Spec Kit (001 a 005)
├── docs/
│   ├── ROADMAP.md                     # Hitos H001–H005
│   └── adr/                           # ADRs en formato MADR estricto (002–005)
├── .specify/memory/constitution.md    # Constitución técnica v1.2.0
├── docker-compose.yml                 # Servicios db (pgvector/pgvector:pg16) y api
├── Dockerfile
├── opencode.json                      # Configuración del servidor MCP local sin secretos
├── .env.example                       # Plantilla de variables de entorno
└── TRIAGE_AGENT_LOG.md                # Bitácora de verificación en vivo (Casos 1–6)
```

---

## Requisitos e Instalación

- **Python 3.10+** y **[`uv`](https://docs.astral.sh/uv/)**
- **Docker / Docker Compose** (opcional, para PostgreSQL + `pgvector`)
- **Google AI Studio API Key** (opcional; si no se configura `GEMINI_API_KEY`, el sistema opera automáticamente en modo determinista `heuristic_fallback`)

```bash
# 1. Instalar dependencias y crear el entorno virtual
uv sync

# 2. Copiar la plantilla de variables de entorno y completar GEMINI_API_KEY si deseas modo IA
cp .env.example .env
```

Variables definidas en [`.env.example`](.env.example):

```env
DATABASE_URL=postgresql://incidentops:incidentops@localhost:5432/incidentops
GEMINI_API_KEY=tu_api_key_de_google_ai_studio
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
```

---

## Modos de Ejecución

### 1. Base de Datos `pgvector` y API con Docker Compose

```bash
# Levantar solo PostgreSQL + pgvector en localhost:5432
docker compose up -d db

# O levantar la pila completa (db + api en localhost:8000)
docker compose up -d --build
```

### 2. API REST (FastAPI)

```bash
uv run uvicorn src.adapters.inbound.api.app:app --reload
```

Endpoints disponibles:
- `GET /health` — Verificación real de conectividad contra la BD (`200` / `503`).
- `POST /api/v1/incidents/triage` — Triaje sin persistencia (`strategy`, `similar_incident_ids`).
- `POST /api/v1/incidents` — Registro persistente con triaje (`triage_strategy`, `similar_incident_ids`), detección de duplicados e indexación semántica.
- `GET /api/v1/incidents/summary` — Resumen de incidentes activos y cumplimiento de SLA (filtrable por `component` y `reference_time`).
- `GET /api/v1/incidents/{incident_id}/sla` — Auditoría determinista de SLA.

### 3. CLI (Typer)

```bash
# Triaje directo
uv run python -m src.adapters.inbound.cli triage \
  --incident-id INC-1001 \
  --raw-text "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en cobros con tarjeta."

# Prueba de fallback determinista sin GEMINI_API_KEY (PowerShell)
$env:GEMINI_API_KEY=""; $env:DATABASE_URL="sqlite:///:memory:"; uv run python -m src.adapters.inbound.cli triage \
  --incident-id INC-FALLBACK-06 \
  --raw-text "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en cobros con tarjeta."

# Otros subcomandos: create, summary, sla, health
uv run python -m src.adapters.inbound.cli health
```

### 4. Servidor MCP (`stdio`)

El servidor MCP expone 6 herramientas (`triage_incident`, `create_incident`, `search_similar_incidents`, `get_active_incidents_summary`, `evaluate_incident_sla`, `check_health`) y se configura mediante [`opencode.json`](opencode.json) (propagando variables vía `{env:...}` sin secretos embebidos):

```bash
uv run python -m src.adapters.inbound.mcp_server
```

---

## Verificación y Quality Gates

```bash
# Auditoría estática de lint y fronteras hexagonales (TID251 / TID252)
uv run ruff check src/

# Suite completa de pruebas automatizadas (BDD y 100% offline con dobles de prueba)
uv run pytest -v
```

### Auditoría de Contexto y Módulos de Dominio (Semana 1)

```bash
uv run python -m src.context_audit --symbol evaluate_sla_status
uv run python -m src.context_audit --compare-formats
uv run python -m src.domain.triage_rules
uv run python -m src.domain.sla_calculator
```

# Bitácora de Desarrollo Guiado por Especificaciones — Semana 2 (`SDD_LOG.md`)

**Estudiante(s)**: `Alejandro Salazar Mejía`  
**Fecha**: `2026-11-22`  
**Modelos Utilizados (Plan/Razonamiento vs. Build/Implementación)**: `Gemini 4 Hydrogen (Medium) en Antigravity — Modo Plan / Razonamiento para Clarify, Plan, Analyze y ADRs; ejecución directa en Build para Implement`

---

## 1. Elicitación con `/speckit.clarify` y Auditoría con `/speckit.analyze`

### 1.1 Feature `003-incident-lifecycle-sla`
- **Ambigüedades y casos borde detectados con `/speckit.clarify`**:
  1. **Generación de identidad y campos opcionales en creación**: Se aclaró que `title` y `raw_text` son obligatorios (rechazando cadenas vacías o solo espacios vía `.strip()` con `422 Unprocessable Entity` en API y código `1` en CLI), mientras `incident_id` se autogenera con formato `INC-<HEX8>` si se omite, `created_at` toma el instante actual y `status` inicia en `"OPEN"`.
  2. **Criterio exacto de duplicado abierto**: Se delimitó que la coincidencia por `duplicate_group_key` solo considera incidentes en estados abiertos (`OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED`), excluyendo explícitamente los `RESOLVED` y el propio identificador recién creado.
  3. **Errores de auditoría de SLA y normalización temporal**: Se diferenció `404 Not Found` (incidente inexistente) de `422 Unprocessable Entity` (`reference_time < created_at`, código `1` en CLI) y se incorporó normalización *naive*/*aware* en `src/domain/sla_calculator.py` para evitar errores de comparación entre fechas con y sin zona horaria.
- **Hallazgos o validaciones de `/speckit.analyze` antes de implementar**:
  - Validó que `IncidentService` delegara exclusivamente en `IncidentRepositoryPort` (`src/application/ports.py`) y que los adaptadores HTTP/CLI obtuvieran el repositorio mediante `src.adapters.outbound.factory` sin importar `sqlite3` ni `SQLiteIncidentRepository`.
  - Detectó que `find_open_duplicates` en `SQLiteIncidentRepository` (heredado de H002) solo filtraba `OPEN` e `IN_PROGRESS`, por lo que se planificó `T001` para incluir `ESCALATION_REQUIRED` antes de implementar la Feature `003`.

### 1.2 Feature `004-postgres-container-runtime`
- **Ambigüedades y RNF aclarados antes de diseñar PostgreSQL/Compose**:
  1. **Semántica real de `/health` y `health` CLI**: Se acordó ejecutar `SELECT 1` real contra el motor configurado: `200 OK` / código `0` con `{"status": "ok", "database": "connected"}` cuando responde, y `503 Service Unavailable` / código `1` con `{"status": "error", "database": "unavailable"}` cuando `check_health()` retorna `False`.
  2. **Selección dual por `DATABASE_URL` y rechazo de esquemas desconocidos**: `postgresql://...` o `postgres://...` instancia `PostgresIncidentRepository` (`psycopg[binary]` sin ORM); `sqlite:///...` o ausencia de variable (`sqlite:///:memory:`) instancia `SQLiteIncidentRepository`; cualquier otro esquema (p. ej. `mysql://`) lanza `ValueError` en lugar de degradar silenciosamente.
  3. **Paridad temporal e independencia de pruebas locales (RNF)**: Ambos motores persisten fechas ISO-8601 en columnas `TEXT` para garantizar paridad determinista al evaluar SLA; además, `PostgresIncidentRepository` inicializa su esquema bajo demanda (`_ensure_schema`) para que `create_repository("postgresql://...")` pueda verificarse contractualmente en `pytest` sin requerir un demonio Docker/PostgreSQL activo.

---

## 2. Comparación Crítica: SDD Manual (Iteración 1) vs. GitHub Spec Kit (Iteración 2 y Retos)

| Dimensión Comparada | SDD Manual (Iteración 1: `001`) | GitHub Spec Kit (Iteración 2 y Retos: `002`–`004`) |
| :--- | :--- | :--- |
| **Separación *QUÉ* vs. *CÓMO* vs. *TAREAS*** | El plan técnico y la lista de tareas quedaron fusionados en la conversación del Modo Plan sin persistirse en `specs/`; `001-triage-endpoint-manual.md` mezclaba rutas HTTP concretas con escenarios BDD. | Separación explícita en artefactos versionados por feature: `spec.md` (*QUÉ* de negocio), `plan.md` (*CÓMO* arquitectónico) y `tasks.md` (tareas ordenadas con trazabilidad `T001`–`TXXX`). |
| **Gestión de ambigüedades (`/speckit.clarify`)** | Dependía de que el humano recordara preguntar por `.strip()`, `422` y paridad CLI; además, se detectó manualmente que el enunciado pedía `P2`/`...-outage` mientras `triage_rules.py` emitía `P3`/`http-502`. | Flujo estructurado antes de planificar (`Clarifications` en `spec.md`), forzando definir estados vacíos (`total_active=0`), `reference_time`, `404` vs. `422`, y `503` antes de diseñar código. |
| **Consistencia contra la Constitución (`/speckit.analyze`)** | Auditoría manual en conversación; sin *quality gate* estático automatizado de fronteras hexagonales. | Auditoría cruzada explícita (`spec.md` ↔ `plan.md` ↔ `tasks.md` ↔ `.specify/memory/constitution.md`) complementada con `uv run ruff check src/` (`TID251`/`TID252`). |
| **Riesgo de verbosidad / exceso de Markdown** | Bajo volumen de archivos, pero diseño efímero en chat que se pierde al compactar o cambiar de sesión. | Mayor cantidad de artefactos (`.specify/`, `spec.md`, `plan.md`, `tasks.md`, `checklists/`), mitigado mediante curaduría humana concisa y checklists enfocados. |

- **Análisis basado en MartinFowler.com (Birgitta Böckeler)**:
  1. **Nivel de SDD en *IncidentOps***: Ubico este proyecto en **Spec-anchored**. A diferencia de *Spec-first* (donde la especificación se redacta al inicio y luego se abandona), aquí `spec.md`, `plan.md`, `tasks.md` y la Constitución evolucionan acoplados al código en cada hito (`002` → `003` → `004`), con pruebas `test_spec_*` mapeadas 1:1 a los escenarios BDD. No es *Spec-as-source* porque no regeneramos ni descartamos el código fuente en `src/` desde las especificaciones: el código Python sigue siendo editado, refactorizado y verificado directamente por ingeniería humana y pruebas unitarias/estáticas.
  2. **Técnicas aplicadas contra "montañas de Markdown"**:
     - En `docs/ROADMAP.md`, se mantuvo una sola tabla ejecutiva de 4 filas en lenguaje de negocio sin rutas ni librerías.
     - En `spec.md`, la skill `bdd-acceptance` impidió filtrar nombres de clases Python o tablas SQL, manteniendo escenarios BDD cortos (`Given / When / Then`).
     - En `plan.md` y `tasks.md`, se realizó curaduría anti-verbosidad eliminando tareas de relleno y verificando cada hito de forma determinista con `uv run pytest -v` y `uv run ruff check src/` en lugar de confiar en revisiones textuales largas.

---

## 3. *Commands* vs. *Agent Skills*, Arquitectura Hexagonal, ADRs y Uso de *Reasoning*

- **Diferencia entre *Commands* (`/speckit.*`) y *Agent Skills* (`hexagonal-architecture`, `bdd-acceptance`, `adr-writer`)**:
  - Los *Commands* de Spec Kit (`/speckit-specify`, `/speckit-clarify`, `/speckit-plan`, `/speckit-tasks`, `/speckit-analyze`, `/speckit-implement`, `/speckit-constitution`) son flujos de trabajo SDD repetibles invocados explícitamente por el usuario; en Antigravity, `specify init --integration agy` los instala en `.agents/skills/speckit-*/SKILL.md` junto con scripts en `.specify/scripts/powershell/`.
  - Las *Agent Skills* especializadas (`hexagonal-architecture`, `bdd-acceptance`, `adr-writer`) funcionan con **carga progresiva (*progressive disclosure*)**: al inicio de la sesión solo se indexa su `name` y `description` en el contexto, y las instrucciones completas de `SKILL.md` se cargan bajo demanda únicamente cuando la tarea toca fronteras en `src/`, escenarios BDD o redacción de ADRs, evitando inflar `AGENTS.md` en cada turno.
  - El orden causal **ADR → Constitución → Hito** fue indispensable porque una Constitución adopta decisiones ya evaluadas con *trade-offs*, no las impone arbitrariamente: primero `ADR-003` justificó la Arquitectura Hexagonal antes de fijarla en `docs/constitution.md`, y en el Reto 2 primero `ADR-004` evaluó ORM vs. `psycopg[binary]` y topología multi-contenedor para reemplazar parcialmente la restricción de `ADR-001`, luego `/speckit-constitution` actualizó `.specify/memory/constitution.md` (`v1.1.0`), y recién entonces se especificó `004-postgres-container-runtime`.

- **Valor de la Arquitectura Hexagonal**:
  - Centralizar los casos de uso en `IncidentService` (`src/application/services.py`) y abstraer la persistencia tras `IncidentRepositoryPort` (`src/application/ports.py`) permitió que FastAPI (`src/adapters/inbound/api/`), Typer (`src/adapters/inbound/cli.py`), `SQLiteIncidentRepository` y `PostgresIncidentRepository` compartieran exactamente las mismas reglas de triaje, duplicados y SLA sin modificar una sola línea de `src/domain/`. Asimismo, deja el núcleo listo para conectar un futuro servidor **MCP** como otro adaptador primario en `src/adapters/inbound/` sin duplicar validaciones.

- **Uso intencional de *Reasoning / Extended Thinking***:
  - El razonamiento extendido aportó mayor valor en `/speckit-clarify`, `/speckit-plan`, `/speckit-analyze` y la redacción de `ADR-004`, donde era necesario detectar casos borde sutiles (`ESCALATION_REQUIRED` en duplicados abiertos, normalización *naive*/*aware* en SLA, inicialización diferida de esquema en `PostgresIncidentRepository` para no acoplar `pytest` a un servidor Postgres activo).
  - En `/speckit-implement`, una vez cerrados los contratos en `spec.md`, `plan.md` y `tasks.md`, la ejecución directa y rápida fue más eficiente porque las decisiones estructurales ya estaban resueltas.

---

## 4. Evidencia de Verificación Determinista

- **Análisis estático de fronteras hexagonales (`uv run ruff check src/`)**:
```text
All checks passed!
```

- **Salida completa de `uv run pytest -v`**:
```text
============================= test session starts =============================
platform win32 -- Python 3.10.2, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\alejo\OneDrive - Universidad Nacional de Colombia\Documentos\Semestre 2026-2\ISAIA\starter-project\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\alejo\OneDrive - Universidad Nacional de Colombia\Documentos\Semestre 2026-2\ISAIA\starter-project
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.16.0
collecting ... collected 23 items

tests/test_spec_001_triage.py::test_scenario_1_critical_http_502_payment_gateway PASSED [  4%]
tests/test_spec_001_triage.py::test_scenario_2_account_lockout_mentions_today_no_p0_false_positive PASSED [  8%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422[payload0] PASSED [ 13%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422[payload1] PASSED [ 17%]
tests/test_spec_001_triage.py::test_scenario_3_empty_or_whitespace_inputs_return_422[payload2] PASSED [ 21%]
tests/test_spec_001_triage.py::test_scenario_4_cli_parity_json_output PASSED [ 26%]
tests/test_spec_001_triage.py::test_scenario_5_cli_empty_inputs_exit_1 PASSED [ 30%]
tests/test_spec_002_summary.py::test_sqlite_repository_implements_port PASSED [ 34%]
tests/test_spec_002_summary.py::test_bdd_global_active_incidents_summary_excludes_resolved PASSED [ 39%]
tests/test_spec_002_summary.py::test_bdd_filtered_active_incidents_summary_by_component PASSED [ 43%]
tests/test_spec_002_summary.py::test_bdd_empty_active_incidents_summary PASSED [ 47%]
tests/test_spec_002_summary.py::test_bdd_cli_summary_parity PASSED       [ 52%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_incident_without_duplicates_returns_201 PASSED [ 56%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_create_incident_detects_open_duplicates_ignoring_resolved PASSED [ 60%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_audit_p2_business_hours_sla_deterministic PASSED [ 65%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_audit_sla_not_found_and_invalid_reference_time PASSED [ 69%]
tests/test_spec_003_lifecycle_sla.py::test_bdd_cli_create_and_sla_parity PASSED [ 73%]
tests/test_spec_003_lifecycle_sla.py::test_naive_and_aware_timestamps_and_domain_fields_persisted PASSED [ 78%]
tests/test_spec_004_runtime_health.py::test_bdd_health_endpoint_200_connected PASSED [ 82%]
tests/test_spec_004_runtime_health.py::test_bdd_health_endpoint_503_unavailable PASSED [ 86%]
tests/test_spec_004_runtime_health.py::test_bdd_factory_selects_sqlite_and_postgres_implementing_port PASSED [ 91%]
tests/test_spec_004_runtime_health.py::test_bdd_cli_health_command PASSED [ 95%]
tests/test_spec_004_runtime_health.py::test_bdd_container_files_structure PASSED [100%]

============================== warnings summary ===============================
.venv\lib\site-packages\fastapi\testclient.py:1
  C:\Users\alejo\OneDrive - Universidad Nacional de Colombia\Documentos\Semestre 2026-2\ISAIA\starter-project\.venv\lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

tests/test_spec_003_lifecycle_sla.py::test_bdd_audit_sla_not_found_and_invalid_reference_time
  C:\Users\alejo\OneDrive - Universidad Nacional de Colombia\Documentos\Semestre 2026-2\ISAIA\starter-project\.venv\lib\site-packages\fastapi\telemetry\_api.py:244: StarletteDeprecationWarning: 'HTTP_422_UNPROCESSABLE_ENTITY' is deprecated. Use 'HTTP_422_UNPROCESSABLE_CONTENT' instead.
    return function(**arguments)

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================= 23 passed, 2 warnings in 3.42s ========================
```

- **Evidencia de CLI Typer y containerización (`docker compose config` / `docker compose up --build`)**:
```text
$ uv run python -m src.adapters.inbound.cli triage --incident-id INC-1001 --raw-text "HTTP 502 Bad Gateway en pasarela de pagos"
{"incident_id": "INC-1001", "severity": "P0", "component": "payments-gateway", "rationale": "Indisponibilidad crítica (HTTP 502) en el flujo de cobros con tarjeta; impacto directo en ingresos.", "recommended_team": "Backend-Core", "duplicate_group_key": "payments-gateway:http-502", "consistency_ratio": 1.0}

$ uv run python -m src.adapters.inbound.cli summary
{"total_active": 0, "breached_count": 0, "incidents": []}

$ uv run python -m src.adapters.inbound.cli health
{"status": "ok", "database": "connected"}

$ docker compose config -q
docker : El término 'docker' no se reconoce como nombre de un cmdlet, función, archivo de script o programa ejecutable.
(Nota: El entorno local Windows no dispone de Docker CLI/daemon instalado; la estructura de Dockerfile, .dockerignore y docker-compose.yml fue verificada mediante test_bdd_container_files_structure en pytest.)
```

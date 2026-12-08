# ADR-006: Adopción de MLflow 3 Autohospedado como Plataforma de Evaluación de Agentes

- **Estado**: Aceptado
- **Fecha**: 2026-12-08
- **Autor(es)**: Equipo de Ingeniería IncidentOps

---

## 1. Contexto y Problema

IncidentOps incorpora agentes basados en LangGraph y modelos de lenguaje para automatizar capacidades críticas como la deduplicación semántica y el triaje de incidentes, coexistiendo con clasificadores deterministas heredados. Al tratarse de componentes no deterministas, las pruebas unitarias y de aceptación convencionales resultan insuficientes para medir regresiones en calidad de clasificación, uso de herramientas o solidez de las justificaciones generadas.

Se requiere seleccionar una plataforma de evaluación sistemática (*Graders & Evals*) que permita ejecutar comparaciones reproducibles entre *baselines* deterministas y agentes LangGraph de forma local y coherente con la topología en contenedores de `docker-compose.yml`, cumpliendo tres restricciones arquitectónicas no negociables:

1. **Aislamiento del núcleo hexagonal**: ni la capa de dominio (`src/domain/`) ni la de aplicación (`src/application/`) ni los adaptadores primarios (`src/adapters/inbound/`) pueden acoplarse a librerías o SDKs de evaluación.
2. **Aislamiento de datos operativos**: las corridas de evaluación y sus corpus semilla no deben leer ni mutar la base de datos operativa (`db`).
3. **Independencia operativa y de licenciamiento**: la plataforma debe ejecutarse de forma autohospedada en equipos de desarrollo locales sin depender de licencias pagas, planes *Enterprise* ni cuentas en la nube de terceros.

---

## 2. Opciones Consideradas

1. **Opción A — MLflow 3 Autohospedado (`ghcr.io/mlflow/mlflow:v3.18.0`)**:
   - *Ventajas*: Licencia Apache 2.0 totalmente abierta; despliegue liviano en un único contenedor con almacenamiento local en volumen SQLite bajo `profiles: ["eval"]` junto a una base de evaluación aislada (`db-eval`); SDK Python unificado (`mlflow.genai.evaluate()`, `@scorer`, `make_judge`) con soporte nativo para proveedores como `gemini:/` y comparación visual directa de corridas, métricas agregadas y trazas.
   - *Desventajas*: Requiere administrar el ciclo de vida del servicio y su volumen localmente; menor especialización exclusiva en grafos de LangChain que las herramientas propietarias de su ecosistema.
2. **Opción B — LangSmith**:
   - *Ventajas*: Estándar nativo del ecosistema LangChain/LangGraph, con integración directa con `openevals` y `agentevals`, visualización profunda de grafos y gestión madura de datasets y experimentos.
   - *Desventajas*: Su plan gratuito funciona exclusivamente en la nube (dependencia de cuentas y envío de trazas a terceros), mientras que el autohospedaje está restringido al plan *Enterprise* pago sobre Kubernetes, incompatible con un entorno local liviano en Docker Compose.
3. **Opción C — Arize Phoenix**:
   - *Ventajas*: Despliegue liviano en un único contenedor basado en estándares abiertos de OpenTelemetry, buena interfaz para inspección de trazas y evaluaciones de LLMs.
   - *Desventajas*: Distribuido bajo Elastic License 2.0 (no aprobada por OSI como código abierto permisivo) y ecosistema Python fragmentado en múltiples paquetes separados para instrumentación, evaluación y cliente.
4. **Opción D — Langfuse Autohospedado**:
   - *Ventajas*: Núcleo de código abierto bajo licencia MIT, interfaz muy completa para observabilidad, gestión de prompts, datasets y evaluación de agentes.
   - *Desventajas*: Su arquitectura autohospedada despliega entre 6 y 7 contenedores (incluyendo ClickHouse, Redis y MinIO), imponiendo un consumo elevado de memoria RAM y complejidad operativa desproporcionada para entornos locales de desarrollo.

---

## 3. Decisión Arquitectónica

Se adopta **MLflow 3 autohospedado** (`ghcr.io/mlflow/mlflow:v3.18.0`) como plataforma oficial de evaluación de agentes de IncidentOps, desplegado junto a una instancia dedicada de PostgreSQL/pgvector (`db-eval`) bajo el perfil opcional `profiles: ["eval"]` en `docker-compose.yml`.

Esta decisión equilibra el licenciamiento abierto (Apache 2.0), la huella mínima de recursos en desarrollo local (un solo contenedor liviano de evaluación con respaldo SQLite) y la cohesión del SDK Python (`mlflow.genai`), permitiendo comparar *baselines* deterministas y agentes LangGraph sin depender de servicios en la nube ni introducir infraestructura pesada.

Para preservar las fronteras hexagonales establecidas en `ADR-003`, todo el código de evaluación, datasets dorados, *scorers* y scripts de inspección reside exclusivamente en un paquete externo (`evals/`), separado de `src/`. Asimismo, el análisis estático mediante Ruff (`TID251`) bloquea la importación de `mlflow` en `src/domain/`, `src/application/` y `src/adapters/inbound/`.

```mermaid
flowchart LR
    subgraph Operacion["Runtime Operativo (Perfil por defecto)"]
        Inbound["src/adapters/inbound/\n(REST / CLI / MCP)"]
        App["src/application/\n(Casos de Uso y Puertos)"]
        Domain["src/domain/\n(Núcleo Puro)"]
        Outbound["src/adapters/outbound/\n(LangGraph / PostgreSQL)"]
        DBOp[("db\n(PostgreSQL Operativo)")]

        Inbound --> App
        App --> Domain
        Outbound --> Domain
        Outbound --> DBOp
    end

    subgraph Evaluacion["Entorno de Evaluación Aislado (profiles: eval)"]
        EvalsPkg["evals/\n(Datasets, Scorers, Runners)"]
        DBEval[("db-eval\n(PostgreSQL + pgvector :5433)")]
        MLflow["mlflow\n(MLflow 3 :5000 + SQLite)"]

        EvalsPkg --> Outbound
        EvalsPkg --> DBEval
        EvalsPkg --> MLflow
    end
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**:
  - **Desacoplamiento estricto**: el núcleo hexagonal (`src/domain/`, `src/application/`, `src/adapters/inbound/`) permanece completamente libre de dependencias de `mlflow`, verificado estáticamente en cada ejecución de Ruff (`TID251`).
  - **Aislamiento de datos**: el uso de `db-eval` bajo `profiles: ["eval"]` garantiza que las semillas, embeddings y corridas de evaluación nunca contaminen la base operativa `db`.
  - **Reproducibilidad local y bajo costo**: cualquier desarrollador puede levantar el entorno completo de evaluación en contenedores sin cuentas externas, sin costos de licencia y con consumo reducido de memoria.
  - **Trazabilidad unificada**: métricas deterministas y veredictos *LLM-as-a-Judge* conviven en una misma corrida y experimento de MLflow 3 para comparación directa.
- **Negativas / Trade-offs**:
  - **Dependencia del perfil `eval`**: los experimentos en vivo requieren mantener arriba los contenedores `db-eval` y `mlflow`, además de conectividad hacia el proveedor LLM para los agentes y jueces.
  - **Persistencia local en SQLite**: el backend SQLite de MLflow es ideal para evaluación local y talleres, pero requeriría migración a un backend relacional dedicado si se desplegara como servicio compartido de equipo en producción.
  - **Disciplina de límites**: al consumir adaptadores de salida desde `evals/`, es necesario mantener la disciplina de no filtrar utilidades de evaluación hacia `src/`.

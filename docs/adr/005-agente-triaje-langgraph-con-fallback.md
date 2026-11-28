# ADR-005: Desacoplamiento del Triaje mediante `TriageClassifierPort`, Agente LangGraph y Respaldo Determinista

- **Estado**: Aceptado
- **Fecha**: 2026-11-28
- **Autor(es)**: Equipo de Ingeniería IncidentOps
- **Reemplaza a**: Parcialmente `ADR-003` y la restricción de «motor de triaje exclusivamente determinista por reglas» de `docs/constitution.md` (al convertir el motor determinista en línea base y mecanismo de respaldo automático detrás de un puerto).

---

## 1. Contexto y Problema

El motor de triaje original de IncidentOps (`triage_rules.py`) clasifica severidad, componente afectado, equipo responsable y clave de correlación mediante coincidencias léxicas literales (`if/elif`). Aunque garantiza determinismo absoluto y cero dependencias externas, presenta fallas estructurales frente al lenguaje operativo real:

- **Falsos negativos por parafraseo**: reportes críticos sin palabras clave literales (como `INC-3102`, donde clientes no pueden completar pagos con tarjeta pero no se menciona `"502"`) degradan a `P3` y al componente genérico `backend-service`.
- **Falsos positivos por términos aislados**: palabras ambiguas fuera de contexto (como `"hoy"`) disparan clasificaciones erróneas sin evaluar la semántica del reporte.
- **Falsos negativos de seguridad**: vulnerabilidades descritas con terminología especializada (como `IDOR` o acceso indebido entre cuentas) no coinciden con reglas literales básicas y omiten el enrutamiento crítico de seguridad.

Al mismo tiempo, IncidentOps debe preservar disponibilidad operativa determinista en entornos sin conexión, sin credenciales (`GEMINI_API_KEY`), ante cuotas agotadas o fallos del proveedor LLM, y mantener intacta la pureza de `src/domain/` y la paridad entre los canales REST, CLI y MCP.

La decisión estructural consiste en definir dónde reside la capacidad agéntica de triaje y cómo se relaciona con el núcleo de dominio, los casos de uso y el motor determinista existente.

---

## 2. Opciones Consideradas

1. **Opción A — Reemplazar `triage_rules.py` dentro de `src/domain/` acoplando `langchain-google-genai` y `langgraph` directamente al dominio**:
   - *Ventajas*: Requiere menos indirección inicial al evitar nuevos puertos y composición adicional; todos los consumidores existentes obtienen la clasificación basada en LLM sin cambiar firmas de construcción de servicios.
   - *Desventajas*: Rompe la pureza de la Arquitectura Hexagonal (`ADR-003`) al introducir dependencias de red, SDKs de proveedores LLM y orquestación externa en `src/domain/`; dificulta las pruebas unitarias deterministas y sin red; acopla la disponibilidad del dominio a la latencia, cuota y disponibilidad de un proveedor externo.

2. **Opción B — Introducir `TriageClassifierPort` en `src/application/ports.py`, conservar `RuleBasedTriageClassifier` sobre `src/domain/` como respaldo determinista e implementar `LangGraphTriageAgent` en `src/adapters/outbound/` reutilizando `IncidentSemanticSearchPort`**:
   - *Ventajas*: Mantiene `src/domain/` 100 % puro y libre de dependencias de frameworks o red; encapsula la integración con LangGraph y Gemini en un adaptador secundario intercambiable; reutiliza la infraestructura semántica existente (`IncidentSemanticSearchPort`) para enriquecer el triaje con incidentes históricos similares sin acoplar el dominio a `pgvector`; garantiza degradación elegante y automática hacia `RuleBasedTriageClassifier` ante fallos, timeouts o ausencia de credenciales, con trazabilidad uniforme en REST, CLI y MCP.
   - *Desventajas*: Incrementa la indirección mediante un nuevo puerto, adaptadores dedicados y lógica de ensamblaje en la fábrica de dependencias; introduce variabilidad inherente a los LLM en el camino primario que exige validación estricta de contratos de salida y pruebas con dobles deterministas.

---

## 3. Decisión Arquitectónica

Se aprueba la **Opción B — Desacoplar la clasificación detrás de `TriageClassifierPort` con `LangGraphTriageAgent` como adaptador secundario y `RuleBasedTriageClassifier` como línea base y respaldo determinista**.

La dirección de dependencias permanece invertida hacia el centro:
- **`src/domain/`** conserva las entidades puras de triaje y las reglas deterministas (`triage_rules.py`) sin dependencias de IA, red ni almacenamiento.
- **`src/application/`** define el contrato `TriageClassifierPort` junto a `IncidentSemanticSearchPort` y orquesta el triaje desde `IncidentService` sin conocer si la clasificación fue ejecutada por el agente LangGraph o por el clasificador determinista.
- **`src/adapters/outbound/`** aloja `LangGraphTriageAgent` (que depende de LangGraph, Gemini y `IncidentSemanticSearchPort`) y `RuleBasedTriageClassifier` (que delega en las reglas puras del dominio y actúa como respaldo automático).
- **`src/adapters/inbound/`** (REST, CLI y MCP) consume únicamente `IncidentService` y expone de forma homogénea el resultado del triaje.

```mermaid
flowchart LR
    subgraph Inbound["Adaptadores de Entrada (src/adapters/inbound/)"]
        REST["API REST"]
        CLI["CLI"]
        MCP["Servidor MCP"]
    end

    subgraph App["Aplicación (src/application/)"]
        SVC["IncidentService"]
        TP["TriageClassifierPort (Protocol)"]
        SP["IncidentSemanticSearchPort (Protocol)"]
    end

    subgraph Domain["Dominio Puro (src/domain/)"]
        MOD["Modelos de Triaje"]
        RULES["Reglas Deterministas (triage_rules)"]
    end

    subgraph Outbound["Adaptadores de Salida (src/adapters/outbound/)"]
        AGENT["LangGraphTriageAgent (LangGraph + Gemini)"]
        FALLBACK["RuleBasedTriageClassifier"]
        PGVEC["PgVectorIncidentSemanticStore"]
    end

    REST --> SVC
    CLI --> SVC
    MCP --> SVC
    SVC --> TP
    SVC --> MOD
    AGENT -. "implementa" .-> TP
    FALLBACK -. "implementa" .-> TP
    PGVEC -. "implementa" .-> SP
    AGENT --> SP
    AGENT --> FALLBACK
    FALLBACK --> RULES
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**:
  - **Preservación de fronteras hexagonales**: `src/domain/` y `src/application/` permanecen aislados de `langgraph`, `langchain-google-genai` y `pgvector`, verificable estáticamente mediante Ruff.
  - **Resiliencia operativa**: cualquier fallo del LLM, timeout o ausencia de credenciales degrada automáticamente al clasificador determinista sin interrumpir el servicio.
  - **Reutilización semántica y paridad multi-canal**: el agente aprovecha el mismo puerto semántico que la detección de duplicados y entrega resultados consistentes en REST, CLI y MCP.
  - **Testabilidad offline**: el agente y los casos de uso pueden validarse en su totalidad con dobles en memoria sin invocar APIs externas.
- **Negativas / Trade-offs**:
  - **Mayor superficie de composición**: la fábrica de dependencias debe seleccionar y cablear los adaptadores según el entorno disponible (PostgreSQL, `pgvector` y credenciales Gemini).
  - **Latencia y costo en el camino agéntico**: el triaje asistido por LLM añade latencia de inferencia y dependencia de cuotas frente a la ejecución puramente en memoria, mitigado mediante respaldo determinista y trazabilidad explícita de la estrategia usada.

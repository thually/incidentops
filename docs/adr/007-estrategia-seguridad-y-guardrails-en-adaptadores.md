# ADR-007: Estrategia de Seguridad y Guardrails en Adaptadores para Agentes y Fronteras

- **Estado**: Aceptado
- **Fecha**: 2026-12-14
- **Autor(es)**: Equipo de Ingeniería IncidentOps

---

## 1. Contexto y Problema

Al incorporar agentes basados en modelos de lenguaje con recuperación semántica (*RAG* sobre `pgvector`), junto con múltiples interfaces de entrada (API HTTP REST, CLI y servidor MCP), IncidentOps introduce nuevas superficies de ataque que no existían en un motor puramente determinista. El análisis de amenazas bajo STRIDE y OWASP Top 10 / OWASP LLM evidencia riesgos críticos en las fronteras del sistema:

1. **Inyección de prompts directa e indirecta (*Indirect RAG Poisoning*, OWASP LLM01)**: reportes entrantes o registros históricos recuperados desde el índice vectorial pueden incluir directivas maliciosas capaces de degradar la severidad de incidentes críticos o forzar la supresión de fallas nuevas como falsos duplicados.
2. **Exceso de agencia y *Confused Deputy* (OWASP LLM06)**: clientes externos conectados vía MCP pueden invocar operaciones de escritura sin restricción de mínimo privilegio o consumir textos provenientes de incidentes externos sin señalización de contenido no confiable.
3. **Exposición en fronteras HTTP y de ejecución**: entradas sin límites estrictos, ausencia de autenticación opcional por clave de API, fugas de detalles internos en excepciones no controladas y ejecución de procesos con privilegios elevados en contenedores.

La decisión arquitectónica estructural consiste en definir **en qué capa y mediante qué topología residen los guardrails de seguridad para agentes LLM/RAG y los controles de frontera**, preservando sin concesiones la pureza del núcleo determinista establecida en `ADR-003` y la autonomía local definida en `ADR-006`.

---

## 2. Opciones Consideradas

1. **Opción A — Defensa en Profundidad y Guardrails Deterministas en la Capa de Adaptadores**:
   - *Ventajas*: Mantiene el núcleo de dominio y la capa de aplicación 100% puros y agnósticos de protocolos, HTTP, MCP y LLMs; concentra el saneamiento textual, la delimitación estructural de datos no confiables y los pisos deterministas post-LLM junto a los adaptadores secundarios de IA, mientras que la autenticación, validación de límites, manejo opaco de errores y controles de mínimo privilegio viven en los adaptadores primarios; latencia despreciable, cero dependencias de red adicionales y verificabilidad 100% *offline* y estática (`TID251`).
   - *Desventajas*: Las reglas heurísticas de detección y saneamiento requieren mantenimiento continuo ante nuevas variantes de ofuscación; exige disciplina arquitectónica para compartir un módulo común de guardrails entre agentes secundarios sin duplicar lógica.
2. **Opción B — Proxy o Modelo Guardia Externo Dedicado (p. ej., Llama Guard / NeMo Guardrails en servicio independiente)**:
   - *Ventajas*: Permite clasificación semántica de entradas y salidas mediante modelos especializados entrenados para detectar ataques complejos o multi-idioma; desacopla el ciclo de actualización de políticas de seguridad del ciclo de despliegue del backend.
   - *Desventajas*: Introduce un nuevo servicio de red con costos adicionales de infraestructura, GPU/memoria o cuota de API externa; incrementa la latencia en cada invocación del agente; agrega un punto de fallo probabilístico sobre otro componente probabilístico y dificulta la ejecución determinista *offline* en pruebas automatizadas locales y CI.
3. **Opción C — Integrar Guardrails de Prompts y Controles de Protocolo en el Dominio y la Aplicación**:
   - *Ventajas*: Centraliza todas las reglas de validación en un solo punto del núcleo antes de despachar a cualquier adaptador.
   - *Desventajas*: Viola directamente la Arquitectura Hexagonal (`ADR-003`) al contaminar el dominio puro con conceptos ajenos al negocio (delimitadores XML para prompts, metadatos de recuperación vectorial, cabeceras HTTP o modos de lectura MCP), dificulta sustituir proveedores o protocolos y rompe la separación de responsabilidades.

---

## 3. Decisión Arquitectónica

Se adopta la **Opción A: Defensa en Profundidad y Guardrails Deterministas en la Capa de Adaptadores**.

Los controles de seguridad se ubican estrictamente en las fronteras que interactúan con el exterior, manteniendo el centro hexagonal intacto:

- **Adaptadores Primarios (Frontera de Entrada)**: Aplican controles propios de cada protocolo y canal bajo principio de mínimo privilegio —autenticación opcional, límites estrictos de tamaño de entrada y manejo opaco de errores en la frontera HTTP; modo solo lectura opcional y advertencias explícitas de contenido no confiable en la frontera MCP— y ejecución del contenedor con usuario sin privilegios.
- **Adaptadores Secundarios de IA (Frontera LLM / RAG)**: Comparten un componente transversal de guardrails deterministas dentro de la capa de salida que ejecuta tres defensas complementarias: (1) inspección y saneamiento de entradas y registros recuperados de memoria vectorial, (2) delimitación estructural explícita de todo dato externo no confiable antes de enviarlo al modelo de lenguaje, y (3) verificación determinista post-LLM que preserva invariantes críticos de seguridad e impide supresiones falsas sin degradar casos benignos, registrando metadatos auditables en la trazabilidad opt-in.
- **Núcleo de Dominio y Aplicación**: Permanecen completamente libres de lógica de prompts, saneamiento XML, seguridad de transporte o instrumentación de observabilidad, preservando el motor determinista como fuente única de verdad y respaldo automático (`ADR-005`).

```mermaid
flowchart LR
    subgraph Externo["Fronteras Externas No Confiables"]
        HTTPClient["Clientes HTTP"]
        MCPHost["Hosts / Agentes MCP"]
        LLM["Proveedor LLM Externo"]
        VecDB[("Índice Vectorial\n(pgvector)")]
    end

    subgraph Inbound["Adaptadores Primarios (Control de Protocolo)"]
        API["Frontera HTTP\n(Auth opcional, límites, errores opacos)"]
        MCP["Frontera MCP\n(Solo lectura opcional, aviso no confiable)"]
    end

    subgraph Core["Núcleo Hexagonal Puro (Sin lógica de LLM/Protocolo)"]
        App["Capa de Aplicación\n(Casos de Uso y Puertos)"]
        Domain["Núcleo de Dominio\n(Invariantes y Reglas Deterministas)"]
    end

    subgraph Outbound["Adaptadores Secundarios (Guardrails IA + Trazas Opt-In)"]
        Guardrails["Guardrails Deterministas\n(Saneamiento, XML, Pisos de Seguridad)"]
        Agents["Agentes LangGraph\n(Triaje y Deduplicación)"]
        Obs["Observabilidad Opt-In\n(Trazas y Metadatos)"]
    end

    HTTPClient --> API
    MCPHost --> MCP
    API --> App
    MCP --> App
    App --> Domain
    App --> Agents
    Agents --> Guardrails
    Agents --> Obs
    Agents --> VecDB
    Agents --> LLM
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**:
  - **Pureza hexagonal preservada**: El dominio y la aplicación conservan cero dependencias hacia frameworks web, MCP, LLMs o librerías de observabilidad, auditables estáticamente en cada cambio.
  - **Defensa en profundidad verificable y sin latencia externa**: La combinación de saneamiento previo, delimitación estructural y validación determinista post-LLM mitiga ataques de inyección directa e indirecta sin añadir saltos de red ni modelos extra, permitiendo pruebas negativas 100% *offline* y deterministas.
  - **Mínimo privilegio y trazabilidad**: Cada frontera expone controles explícitos de contención y metadatos de auditoría que mitigan *Repudiation* y *Elevation of Privilege* sin alterar los contratos funcionales benignos.
  - **Evolución incremental abierta**: Si en el futuro se requiriera un clasificador guardia externo (Opción B), podrá integrarse detrás del mismo límite de adaptadores secundarios sin modificar el núcleo ni los puertos.
- **Negativas / Trade-offs**:
  - **Mantenimiento de patrones y reglas de contención**: Los patrones deterministas de detección y las reglas de piso de seguridad deben calibrarse periódicamente con evaluaciones adversariales y controles benignos para evitar tanto evasiones por ofuscación como *over-blocking*.
  - **Cobertura limitada frente a ataques semánticos puros**: Un atacante que manipule significado sin usar directivas reconocibles ni activar señales críticas puede requerir refinamiento de instrucciones del sistema o, en escalas mayores, complementarse con un modelo clasificador dedicado.
  - **Responsabilidad distribuida por canal**: Cada nuevo adaptador primario que se incorpore en el futuro deberá implementar explícitamente los controles equivalentes de autenticación, límites y señalización de datos no confiables.

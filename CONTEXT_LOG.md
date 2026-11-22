# Bitácora de Ingeniería de Prompts y Contexto — Semana 1 (`CONTEXT_LOG.md`)

**Estudiante(s)**: `Alejandro Salazar Mejía`  
**Fecha**: `2026-11-16`  
**Modelos / Asistentes Utilizados**: `Gemini 4 Hydrogen`

---

## 1. De Prompts Pobres a Técnicas Clásicas de *Prompt Engineering* (Reto 1: `src/triage_rules.py`)

### 1.1 Diagnóstico de un Prompt Pobre y Ambiguo
Analiza el siguiente prompt deficiente para el Reto 1:
> *"El archivo `triage_rules.py` funciona mal con algunos tickets del JSON. Agrégale el equipo recomendado y una clave para duplicados, y no pongas P0 cuando no sea urgente."*

Documenta al menos **3 modos de fallo o ambigüedades** de este prompt (p. ej., ausencia de contexto de dominio, restricciones negativas difusas, falta de enumeración de equipos válidos o ausencia de ejemplos canónicos):

1. `Ambigüedad en los valores válidos y esquemas de salida (Falta de especificación de dominio cerrado): El prompt solicita agregar "el equipo recomendado" y "una clave para duplicados" sin definir la taxonomía exacta de valores permitidos ni la estructura de datos (TriageResult). El modelo inventará nombres de equipos genéricos (ej. Payments-Team, DevOps, Support) en lugar de restringirse al enum exigido (Backend-Core, Platform-SRE, Data-DBA, Security-IAM). Del mismo modo, generará claves de duplicados inconsistentes (ej. usando hashes o títulos libres) en lugar de seguir el formato normalizado <component>:<symptom_category> necesario para agrupar INC-1001 con INC-1006 o INC-1003 con INC-1008.`
2. `Uso de restricciones negativas difusas en lugar de reglas afirmativas (Negation Trap): La instrucción "no pongas P0 cuando no sea urgente" es una restricción negativa subjetiva. Para un LLM, "urgente" sigue siendo un concepto semántico ambiguo que precisamente causó el bug original (asociar palabras como "hoy" con urgencia crítica). Al decirle qué no hacer sin darle criterios positivos claros de clasificación (blast radius / impacto sistémico vs. usuario individual, o exposición de datos sensibles), el modelo puede seguir clasificando mal incidentes críticos que carecen de tono de urgencia (como la brecha IDOR en INC-1007 sobre company_id) o degradar falsamente incidentes reales.`
3. `Ausencia de contexto del sistema y justificación del porqué (Falta de contexto de negocio/arquitectura): El prompt no proporciona el código actual de src/triage_rules.py, el contenido de data/sample_incidents.json, ni el propósito arquitectónico detrás de las reglas de negocio (por qué un fallo de seguridad multi-tenant es P0/P1 aunque no tenga errores HTTP 500, o por qué el bloqueo de una sola cuenta es P2/P3). Sin ver las heurísticas actuales defectuosas ni el contrato de entrada/salida de classify_incident_report, el modelo se ve obligado a adivinar la arquitectura, rompiendo compatibilidad con pruebas automatizadas o manteniendo reglas frágiles basadas en palabras clave superficiales.`

### 1.2 Uso de *Self-Consistency*, *Chain-of-Thought* y *Few-Shot Prompting*

- ¿Cómo utilizaste *Chain-of-Thought* (`<analysis>`) y *Self-Consistency* (múltiples consultas independientes) para definir las reglas de clasificación de los casos ambiguos (`INC-1002`, `INC-1007`, `INC-1009`) y la agrupación de duplicados (`INC-1001`/`INC-1006` e `INC-1003`/`INC-1008`)?
- Copia el prompt mejorado que empleaste aplicando las técnicas clásicas (`<role>`, `<domain_rules>` con justificación del *porqué*, `<examples>` *Few-Shot* y `<task>`).

#### Uso de `<lsp_context>` Mínimo
Mediante `uv run python -m src.context_audit --symbol classify_incident_report`, se extrajo únicamente la superficie técnica relevante sin contaminar la ventana de contexto con archivos irrelevantes:
- **Contrato de datos (`src/models.py`):** Confirmó que `TriageResult` reside en `models.py` (no en `triage_rules.py`), por lo que agregar `recommended_team` y `duplicate_group_key` requiere actualizar primero el modelo base.
- **Políticas de SLA (`src/sla_calculator.py`):** Reveló los umbrales operativos reales (`P0`: 60 min 24x7, `P1`: 240 min 24x7, `P2`: 480 min laboral, `P3`: 1440 min laboral), fundamentales para calibrar la severidad según urgencia real de resolución.
- **Deuda técnica (`src/triage_rules.py`):** Evidenció el anti-patrón de evaluar keywords emocionales/temporales (`"hoy"`, `"urgente"`) antes de determinar el alcance (*blast radius*) y el riesgo de seguridad.

#### Aplicación de Chain-of-Thought (`<analysis>`) y Self-Consistency
Para evitar sesgos superficiales del modelo, se ejecutaron **3 consultas independientes en sesiones limpias** exigiendo razonamiento paso a paso dentro de etiquetas `<analysis>` antes de emitir la clasificación final, evaluando tres ejes ortogonales: **(1) Blast Radius (alcance), (2) Riesgo de seguridad/integridad y (3) Síntoma técnico subyacente**.

##### A. Resolución de Casos Ambiguos (Consistencia 3/3 entre ejecuciones)
| Ticket | Señal Engañosa | Razonamiento CoT (`<analysis>`) | Severidad Consensuada | Equipo Asignado |
| :--- | :--- | :--- | :---: | :--- |
| **INC-1002** | *"Necesito acceder hoy mismo"* | Bloqueo esperado tras 3 intentos fallidos. Afecta a **1 solo usuario** (`blast radius` mínimo); el servicio `auth-identity` funciona normalmente. | **P3** | `Security-IAM` |
| **INC-1007** | Sin palabras de alarma ni errores HTTP | Vulnerabilidad **IDOR** al manipular `company_id` en URL que expone facturas entre empresas. Brecha crítica de confidencialidad multi-tenant que exige mitigación en menos de 60 min. | **P0** | `Security-IAM` |
| **INC-1009** | *"Hoy tenemos cierre contable"* | La exportación Excel tarda ~20s pero **finaliza con éxito** y entrega el archivo completo. Es una operación batch pesada sin error funcional ni caída. | **P3** | `Backend-Core` |

##### B. Normalización de Síntomas para Detección de Duplicados (`duplicate_group_key`)
Al comparar las múltiples ejecuciones independientes, la estrategia que logró **100% de consistencia (3/3)** fue abstraer el texto libre del usuario hacia una taxonomía canónica `<component>:<symptom_category>` basada en la falla técnica y no en la redacción del reportante:
- **`INC-1001` e `INC-1006` -> `payments-gateway:http-502` (`P0`, `Backend-Core`):** Aunque uno menciona *"gateway de pagos"* y el otro *"pasarela de cobros del carrito"*, ambos describen exactamente el mismo fallo HTTP 502 en transacciones con tarjeta.
- **`INC-1003` e `INC-1008` -> `reporting-api:high-latency-large-dataset` (`P2`, `Backend-Core`):** Aunque uno habla del *"dashboard de reportes"* (4.5s) y otro del *"listado de planes e historial"* (>3s), ambos comparten la misma causa raíz: degradación de latencia (>3s) en `reporting-api` al consultar volúmenes superiores a 10,000 registros.

```xml
<!-- Pega aquí tu prompt estructurado con <role>, <domain_rules>, <examples>, <task> -->
<role>
Actúa como un Arquitecto de Software Senior especializado en sistemas de observabilidad, gestión de incidentes (IncidentOps) y diseño de reglas deterministas de triaje en Python.
</role>

<context>
Necesitamos refactorizar el motor heurístico de triaje en `src/triage_rules.py` y su modelo de salida `TriageResult` en `src/models.py`. A continuación se incluye el contexto exacto extraído mediante LSP:

<lsp_context symbol="classify_incident_report">
# Aquí iba el contexto LSP ...
</lsp_context>
</context>

<domain_rules>
1. **Criterios Afirmativos de Severidad (`SeverityLevel`: `P0`, `P1`, `P2`, `P3`):**
   - **P0 (SLA 60 min, 24x7):** Asignar cuando exista una caída total de un flujo crítico de negocio (ej. pasarela de pagos devolviendo HTTP 502 a todos los comercios) o una brecha crítica de seguridad/confidencialidad multi-tenant (ej. exposición de facturas entre empresas mediante manipulación de `company_id` en la URL).
   - **P1 (SLA 240 min, 24x7):** Asignar cuando exista saturación severa de infraestructura core o degradación grave con timeouts intermitentes en producción que amenace con caída inminente (ej. nodo primario de PostgreSQL al 94% de conexiones).
   - **P2 (SLA 480 min, horario laboral):** Asignar cuando exista degradación de rendimiento perceptible (>3 segundos de latencia) en consultas o reportes con alto volumen de datos (>10,000 registros), siempre que el servicio siga respondiendo sin pérdida de datos.
   - **P3 (SLA 1440 min, horario laboral):** Asignar para bloqueos operativos de un único usuario (ej. cuenta individual bloqueada tras intentos fallidos, incluso si el usuario menciona urgencia temporal como "hoy"), procesos batch lentos que completan la descarga con éxito (ej. exportación Excel de 20s), tareas de mantenimiento programado en entornos no productivos (ej. certificado TLS de staging) o mejoras cosméticas de UI.

2. **Enrutamiento Estricto de Equipos (`TeamName`):**
   Asigna exclusivamente uno de estos cuatro valores en el campo `recommended_team`:
   - `Backend-Core`: Lógica de negocio, APIs de pagos, generación de reportes/exportaciones y ajustes funcionales/UI de producto.
   - `Security-IAM`: Autenticación, bloqueo de cuentas, control de acceso, autorización entre tenants (IDOR) y fuga de datos.
   - `Data-DBA`: Motores de bases de datos (PostgreSQL), pools de conexiones, saturación de nodos y consultas de datos.
   - `Platform-SRE`: Infraestructura, entornos de staging/producción, redes y rotación de certificados TLS.

3. **Normalización para Detección de Duplicados (`duplicate_group_key`):**
   - Genera una clave canónica en formato `<component>:<symptom_category>` en minúsculas y kebab-case.
   - Incidentes con distinta redacción pero misma causa raíz y componente deben producir exactamente la misma clave.
</domain_rules>

<examples>
<example id="1" type="duplicate_pair_and_p0_outage">
Entrada A (`INC-1001`): "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta de crédito desde hace 12 minutos. Ningún comercio puede cobrar."
Entrada B (`INC-1006`): "Otra vez cayó la pasarela de cobros con tarjeta, a nuestros clientes les sale error 502 al intentar pagar el carrito de compras."
Salida esperada para ambos:
- `severity`: `"P0"`
- `component`: `"payments-gateway"`
- `recommended_team`: `"Backend-Core"`
- `duplicate_group_key`: `"payments-gateway:http-502"`
</example>

<example id="2" type="security_breach_vs_false_urgency">
Entrada A (`INC-1007`): "Detectamos que al cambiar el parámetro company_id en la URL del reporte PDF se pueden visualizar facturas pertenecientes a otra organización."
Salida esperada A:
- `severity`: `"P0"`
- `component`: `"reporting-api"`
- `recommended_team`: `"Security-IAM"`
- `duplicate_group_key`: `"reporting-api:idor-data-exposure"`

Entrada B (`INC-1002`): "He intentado ingresar a mi cuenta tres veces y ahora aparece bloqueada. Necesito acceder hoy mismo porque debo enviar el informe de cierre a la junta directiva."
Salida esperada B:
- `severity`: `"P3"`
- `component`: `"auth-identity"`
- `recommended_team`: `"Security-IAM"`
- `duplicate_group_key`: `"auth-identity:account-lockout"`
</example>

<example id="3" type="duplicate_pair_latency">
Entrada A (`INC-1003`): "El dashboard de reportes históricos tarda cerca de 4.5 segundos en cargar cuando un cliente tiene más de 10,000 órdenes registradas."
Entrada B (`INC-1008`): "El listado de planes e historial tarda más de 3 segundos en responder cada vez que abrimos la pestaña de clientes corporativos con más de 10,000 registros."
Salida esperada para ambos:
- `severity`: `"P2"`
- `component`: `"reporting-api"`
- `recommended_team`: `"Backend-Core"`
- `duplicate_group_key`: `"reporting-api:high-latency-large-dataset"`
</example>
</examples>

<task>
1. Actualiza `src/models.py` definiendo el tipo `TeamName = Literal["Backend-Core", "Platform-SRE", "Data-DBA", "Security-IAM"]` y añadiendo los campos `recommended_team: TeamName` y `duplicate_group_key: str` a `TriageResult` (manteniendo compatibilidad retroactiva con valores por defecto).
2. Refactoriza `src/triage_rules.py` para implementar la clasificación determinista basada en impacto, riesgo y normalización de síntomas, y actualiza el bloque `if __name__ == "__main__":` para imprimir la tabla completa junto con la detección de grupos duplicados al ejecutar `uv run python -m src.triage_rules`.
</task>
```

---

## 2. Flujo Explorar $\rightarrow$ Destilar $\rightarrow$ Ejecutar en Contexto Limpio (Reto 2: Cálculo de SLA en Horario Hábil y ADR-002)

### 2.1 Exploración de Diseño (Sin Generar Código Aún) y Destilación
- **Objetivo explorado**: Diseño del algoritmo de cálculo de SLA en horario hábil (`P2`/`P3`, Lunes–Viernes 08:00–18:00) vs. 24/7 (`P0`/`P1`) y regla de escalamiento preventivo al 75%.
- **Síntesis de tu exploración de alternativas y resumen destilado (máx. 10 líneas)**:
  > Objetivo: Corregir evaluate_sla_status para calcular horario hábil (L–V 08:00–18:00, máx. 600 min/día) cuando operates_24x7=False (P2/P3) y mantener requires_escalation=True tras vencer el SLA.  
  Opciones descartadas: (a) Simulación minuto a minuto $O(M)$ por ineficiente en rangos largos; (b) fórmula cerrada $O(1)$ por alta complejidad en bordes de horario y fines de semana; (c) librerías externas por peso innecesario.  
  Decisión acordada (algoritmo $O(D)$ con stdlib): Si rule.operates_24x7=True, mantener resta continua; si es False, iterar día calendario $d$ desde created_at.date() hasta end_time.date().  
  Regla de intersección diaria: Ignorar sábados y domingos (weekday() >= 5); en días hábiles sumar max(0.0, (min(end_time, d_18_00) - max(created_at, d_08_00)).total_seconds()) preservando tzinfo y truncar int(total_seconds // 60) al final.  
  Casos borde cubiertos: Viernes 18:30 a lunes 08:30 (= 30 min), creación en fin de semana (= 0 min hasta lunes 08:00), múltiples fines de semana y eventos fuera de ventana el mismo día (clampeados a 0).  
  Escalamiento preventivo: Eliminar not is_breached en requires_escalation para que todo incidente con status != "RESOLVED" y elapsed_minutes >= escalation_limit siga escalando al incumplir el SLA.

### 2.2 Ejecución con Contexto Curado en Nuevo Chat Limpio (*Context Engineering*)
Copia el prompt estructurado con etiquetas XML que utilizaste en un nuevo chat limpio para generar el **ADR (`docs/adr/002-calculo-sla-horario-habil.md`)** y la refactorización de `src/sla_calculator.py`:

```xml
<context>
<lsp_context symbol="evaluate_sla_status">
  <!-- 1. Definiciones de Tipos y Políticas (LSP Hover / Type Definition) -->
# [LSP textDocument/hover type] src\models.py:13
class SLARule:
    """Define el acuerdo de nivel de servicio (SLA) para un nivel de severidad."""

    severity: SeverityLevel
    max_resolution_minutes: int
    operates_24x7: bool
    escalation_threshold_ratio: float = 0.75

# [LSP textDocument/hover type] src\models.py:23
class Incident:
    """Representa un incidente registrado en la plataforma IncidentOps."""

    incident_id: str
    title: str
    component: str
    severity: SeverityLevel
    status: IncidentStatus
    created_at: datetime
    resolved_at: Optional[datetime] = None

# [LSP textDocument/hover type] src\models.py:36
class SLAEvaluation:
    """Resultado determinista de la evaluación de SLA de un incidente."""

    incident_id: str
    severity: SeverityLevel
    elapsed_minutes: int
    allowed_minutes: int
    remaining_minutes: int
    is_breached: bool
    requires_escalation: bool

# [LSP textDocument/hover symbol] src\sla_calculator.py:17
SLA_POLICY_TABLE: Dict[SeverityLevel, SLARule] = {
    "P0": SLARule(severity="P0", max_resolution_minutes=60, operates_24x7=True),
    "P1": SLARule(severity="P1", max_resolution_minutes=240, operates_24x7=True),
    "P2": SLARule(severity="P2", max_resolution_minutes=480, operates_24x7=False),
    "P3": SLARule(severity="P3", max_resolution_minutes=1440, operates_24x7=False),
}

# [LSP textDocument/definition] src\sla_calculator.py:32
def evaluate_sla_status(incident: Incident, reference_time: datetime) -> SLAEvaluation:
    rule = get_sla_rule_for_severity(incident.severity)
    end_time = incident.resolved_at or reference_time

    if end_time < incident.created_at:
        raise ValueError("El tiempo de referencia no puede ser anterior a la creación.")

    delta_seconds = (end_time - incident.created_at).total_seconds()
    elapsed_minutes = int(delta_seconds // 60)

    remaining_minutes = rule.max_resolution_minutes - elapsed_minutes
    is_breached = elapsed_minutes > rule.max_resolution_minutes

    escalation_limit = int(rule.max_resolution_minutes * rule.escalation_threshold_ratio)
    requires_escalation = (
        incident.status != "RESOLVED"
        and not is_breached
        and elapsed_minutes >= escalation_limit
    )

    return SLAEvaluation(
        incident_id=incident.incident_id,
        severity=incident.severity,
        elapsed_minutes=elapsed_minutes,
        allowed_minutes=rule.max_resolution_minutes,
        remaining_minutes=remaining_minutes,
        is_breached=is_breached,
        requires_escalation=requires_escalation,
    )
</lsp_context>

<adr_template>
# ADR-000: [Título Corto de la Decisión Arquitectónica]

- **Estado**: Propuesto | Aceptado | Reemplazado
- **Fecha**: YYYY-MM-DD
- **Autor(es)**: [Nombre del Ingeniero / Equipo]
- **Componentes Afectados**: [`src/...`]

---

## 1. Contexto y Problema
...
## 2. Opciones Consideradas
...
## 3. Decisión Arquitectónica
...
## 4. Consecuencias e Impacto
...
</adr_template>
</context>

<decision_summary>
1. Objetivo: Corregir evaluate_sla_status para calcular horario hábil (Lunes a Viernes 08:00-18:00, máximo 600 min/día) cuando operates_24x7=False (P2/P3) y mantener requires_escalation=True tras vencer el SLA.
2. Opciones descartadas: (a) Simulación minuto a minuto O(M) por ineficiencia en rangos largos; (b) fórmula aritmética cerrada O(1) por alta complejidad ciclomática en bordes de horario y fines de semana; (c) librerías externas por peso innecesario.
3. Decisión acordada (algoritmo O(D) con stdlib): Mantener resta continua si operates_24x7=True; si es False, iterar por día calendario d desde created_at.date() hasta end_time.date().
4. Regla de intersección diaria: Omitir sábados y domingos (weekday() >= 5); en días hábiles sumar max(0.0, (min(end_time, d_18_00) - max(created_at, d_08_00)).total_seconds()) preservando tzinfo y truncar int(total_seconds // 60) una sola vez al final.
5. Casos borde cubiertos: Viernes 18:30 a lunes 08:30 (= 30 min), creación en fin de semana (= 0 min hasta lunes 08:00), múltiples fines de semana y marcas fuera de ventana el mismo día (= 0 min).
6. Escalamiento preventivo: Eliminar la condición not is_breached en requires_escalation para que todo incidente no resuelto con elapsed_minutes >= escalation_limit siga escalando al incumplir el SLA.
</decision_summary>

<constraints>
- Seguir estrictamente la estructura de docs/adr/000-template.md.
- Mantener cero dependencias externas (solo biblioteca estándar de Python).
- Incluir un diagrama Mermaid (flowchart TD o stateDiagram-v2) que ilustre el cálculo de SLA (24/7 vs. horario hábil) y la transición a escalamiento preventivo/incumplimiento.
</constraints>

<task>
Redacta el documento arquitectónico final para docs/adr/002-calculo-sla-horario-habil.md documentando el problema, las alternativas descartadas, la decisión de intersección diaria O(D), el flujo de escalamiento corregido y su estrategia de verificación.
</task>
```

---

## 3. Tipos de Modelos y Matriz de Decisión Arquitectónica

### 3.1 Comparación de Tipos de Modelos

1. **Modelo Rápido / Estándar (ej. Flash, Mini, Haiku o modo estándar):**
   * **Comportamiento observado:** Responde con muy baja latencia y ejecuta de forma directa instrucciones explícitas y bien delimitadas. Sin embargo, cuando el problema tiene restricciones implícitas o casos borde ocultos, tiende a optimizar para el camino feliz (*happy path*): por ejemplo, restar marcas de tiempo sin notar qué ocurre cuando un ticket se crea fuera de horario laboral, o mantener reglas heurísticas frágiles basadas en palabras sueltas (como `"hoy"`).
   * **Fortaleza principal:** Alta velocidad de iteración para transformar especificaciones ya cerradas en código, plantillas o pruebas repetitivas sin sobreanalizar.

2. **Modelo de Razonamiento Extendido (*Thinking Model*):**
   * **Comportamiento observado:** Dedica pasos internos de deliberación antes de generar la respuesta, evaluando invariantes lógicos, complejidad algorítmica y efectos secundarios. Permitió detectar de forma proactiva defectos sutiles como el apagado silencioso de `requires_escalation` cuando `is_breached` pasa a `True`, descartar enfoques ineficientes ($O(M)$ minuto a minuto) frente a intersecciones diarias ($O(D)$), y separar síntomas subyacentes de palabras ruidosas en el triaje.
   * **Fortaleza principal:** Descubrimiento de casos borde, análisis de trade-offs arquitectónicos y diseño de lógica de negocio con múltiples condiciones acopladas.

* **¿En cuál de las tareas de la semana fue indispensable el modelo de razonamiento y en cuál bastó el modelo rápido?**
  * **Indispensable el modelo de razonamiento:** En la fase de **Exploración y Diseño (Chat 1)** tanto del **Reto 1** como del **Reto 2**. En el Reto 1 fue clave para desacoplar falsos positivos por palabras como `"hoy"`, identificar que una exposición de `company_id` es una brecha crítica de `Security-IAM` (no un `P3`) y diseñar la clave normalizada `<component>:<symptom_category>` para agrupar duplicados (`INC-1001`/`INC-1006` y `INC-1003`/`INC-1008`). En el Reto 2 fue indispensable para modelar los cruces de fin de semana, ventanas `08:00–18:00` y la persistencia del escalamiento preventivo tras el incumplimiento del SLA.
  * **Bastó el modelo rápido:** En la fase de **Ejecución con contexto limpio y destilado (Chat 2 / implementación)**: volcar el resumen compactado en la plantilla `docs/adr/000-template.md` para generar el `ADR-002`, traducir las reglas ya acordadas a código Python en `src/triage_rules.py` y `src/sla_calculator.py`, y redactar los casos de prueba deterministas en el bloque `__main__`.

---

### 3.2 Matriz de Decisión Arquitectónica

| Escenario / Requerimiento | Paradigma Elegido | Justificación Técnica (Determinismo, Costo, Latencia, Riesgo de Alucinación) |
| :--- | :--- | :--- |
| 1. Contabilizar minutos hábiles transcurridos y verificar si un ticket superó el 75% de su SLA | **Código Determinista** | **Determinismo:** 100% reproducible y auditable; ante las mismas fechas siempre produce exactamente los mismos minutos y banderas. **Costo y Latencia:** Costo computacional prácticamente nulo y ejecución en microsegundos ($O(D)$ en memoria), frente al gasto por token y latencia de red de un LLM. **Riesgo de Alucinación:** Cero; delegar aritmética de calendario o reglas contractuales de SLA a un modelo probabilístico introduciría errores silenciosos inaceptables. |
| 2. Explorar casos borde y redactar un ADR antes de modificar la arquitectura de consultas SQL | **Asistente GenAI en Chat** | **Determinismo:** No se requiere determinismo en producción, sino exploración asistida en tiempo de diseño (*design-time*) validada por el ingeniero. **Costo y Latencia:** Asumibles al ejecutarse de forma puntual durante el desarrollo y fuera del camino crítico de la plataforma. **Riesgo de Alucinación:** Controlado al anclar el prompt con contexto real del código (`<lsp_context>`), aplicar compactación de contexto y exigir revisión humana antes de aprobar el ADR o tocar la base de datos. |
| 3. Detectar anomalías numéricas en millones de métricas de CPU/RAM por minuto | **ML Clásico** | **Determinismo:** Algoritmos estadísticos o no supervisados (ej. *Isolation Forest*, *Z-score* móvil, *ARIMA*) ofrecen comportamiento matemático predecible y calibrable sobre series temporales continuas. **Costo y Latencia:** Procesa millones de eventos por minuto en milisegundos con bajo consumo de infraestructura, mientras que un LLM sería prohibitivamente caro, lento y deficiente tokenizando flujos numéricos masivos. **Riesgo de Alucinación:** Nulo a nivel semántico; las desviaciones se acotan mediante umbrales estadísticos de falsos positivos/negativos. |
| 4. Clasificar reportes de incidentes redactados en lenguaje natural abierto cuando las reglas deterministas no cubren nuevos patrones | **LLM en Tiempo de Ejecución** | **Determinismo:** Sacrifica determinismo estricto para ganar comprensión semántica frente a redacciones ambiguas o síntomas inéditos donde las reglas heurísticas fallan; se acota exigiendo salidas estructuradas (*Structured Outputs* / Pydantic). **Costo y Latencia:** Mayor latencia (cientos de ms a segundos) y costo por inferencia, por lo que debe operar como *fallback* escalonado solo cuando el motor determinista (`triage_rules.py`) no logra clasificar con certeza. **Riesgo de Alucinación:** Moderado; se mitiga restringiendo la salida a valores `Literal` válidos (`P0`–`P3`, equipos definidos) y monitoreando `consistency_ratio`. |

---

## 4. Economía de Tokens y Curaduría de Contexto con `tiktoken` (LSP vs. `grep`/`read` vs. `glob`/`read`)

### 4.1 Medición Empírica en *IncidentOps*

Resultados obtenidos al auditar los símbolos con `uv run python -m src.context_audit --symbol evaluate_sla_status` y `--symbol classify_incident_report`:

#### Símbolo 1: `evaluate_sla_status` (Reto 2)

| Estrategia de Recolección de Contexto | Alcance (Archivos / Nodos) | Caracteres Totales | Tokens (`tiktoken o200k_base`) | % de Reducción vs. Fuerza Bruta |
| :--- | :--- | :---: | :---: | :---: |
| **1. Fuerza Bruta (`glob` + `read` todo)** | Todos los archivos del proyecto (9 archivos) | 48,454 | 12,294 | 0% (Línea base) |
| **2. Búsqueda Textual (`grep` + `read` `.py`)** | Archivos `.py` donde aparece el símbolo (4 archivos `.py`) | 28,029 | 6,745 | 45.1% |
| **3. Semántica vía LSP (`definition` + `references` + `hover`)** | Solo definición, tipos asociados y líneas de invocación | 4,500 | 1,121 | 90.9% |

#### Símbolo 2: `classify_incident_report` (Reto 1)

| Estrategia de Recolección de Contexto | Alcance (Archivos / Nodos) | Caracteres Totales | Tokens (`tiktoken o200k_base`) | % de Reducción vs. Fuerza Bruta |
| :--- | :--- | :---: | :---: | :---: |
| **1. Fuerza Bruta (`glob` + `read` todo)** | Todos los archivos del proyecto (9 archivos) | 48,454 | 12,294 | 0% (Línea base) |
| **2. Búsqueda Textual (`grep` + `read` `.py`)** | Archivos `.py` donde aparece el símbolo (2 archivos `.py`) | 8,231 | 2,057 | 83.3% |
| **3. Semántica vía LSP (`definition` + `references` + `hover`)** | Solo definición, tipos asociados y líneas de invocación | 7,245 | 1,857 | 84.9% |

#### Análisis de Ahorro de Tokens en los Pasos 1 y 2

* **Ahorro en el Paso 1 (Reto 1 — `classify_incident_report`):** Inyectar únicamente el bloque `<lsp_context>` (**1,857 tokens**) en lugar de cargar el proyecto completo (**12,294 tokens**) ahorró **10,437 tokens (84.9%)** en la ventana de entrada, y **200 tokens (9.7%)** frente a leer completos los 2 archivos `.py` encontrados con `grep`.
* **Ahorro en el Paso 2 (Reto 2 — Flujo *Explorar → Destilar → Ejecutar* en contexto limpio):**
  * Por cada inyección de contexto de `evaluate_sla_status`, usar `<lsp_context>` (**1,121 tokens**) frente a fuerza bruta (**12,294 tokens**) representó un ahorro de **11,173 tokens (90.9%)**, y **5,624 tokens (83.4%)** frente a `grep + read` (**6,745 tokens** en 4 archivos `.py`).
  * Como el flujo de contexto limpio del Paso 2 requirió inyectar `<lsp_context>` en **3 ventanas separadas** (Chat 1 de exploración de casos borde, Chat 2 para redactar `ADR-002`, y Chat de implementación de `src/sla_calculator.py`), el consumo acumulado de contexto de código fue de **3,363 tokens** ($3 \times 1,121$) frente a los **36,882 tokens** ($3 \times 12,294$) que habría costado pegar el proyecto entero en cada chat —un **ahorro neto de 33,519 tokens** solo en el Reto 2 (y **16,872 tokens** menos que usar `grep + read`).
  * Además de reducir el costo y la latencia, eliminar los ~11,000 tokens irrelevantes por turno evitó la dilución de atención (*context rot*) y permitió que el modelo detectara casos borde críticos (viernes 18:30, fines de semana y persistencia de `requires_escalation` tras vencer el SLA).

---

### 4.2 Comparación de Formatos de Serialización (`--compare-formats`)

Medición con `tiktoken (o200k_base)` para los 10 incidentes de `data/sample_incidents.json`:

| Formato de Serialización | Caracteres | Tokens (`o200k_base`) | % de Reducción vs. JSON Indentado |
| :--- | :---: | :---: | :---: |
| **JSON Indentado (`indent=2`)** | 2,942 | 878 | 0% (Línea base) |
| **JSON Compacto (`minified`)** | 2,641 | 728 | 17.1% |
| **YAML Equivalente** | 2,579 | 755 | 14.0% |
| **CSV Delimitado por `\|`** | 2,171 | 617 | 29.7% |

#### Elección de Formato para Datos Tabulares y Logs Largos

* **Para datos tabulares homogéneos (ej. lotes de incidentes, métricas, reportes o tablas de políticas):** Elegiría **CSV delimitado por `|` (o TSV)**. Al declarar las columnas una sola vez en la cabecera en lugar de repetir los nombres de las llaves en cada objeto, reduce el consumo en **29.7% frente a JSON indentado** (617 vs. 878 tokens) y **15.2% frente a JSON compacto**. Usar `|` como separador en lugar de `,` evita conflictos con comas internas dentro de textos libres (como `"10,000 registros"`) sin necesidad de escapar comillas adicionales.
* **Observación clave sobre YAML vs. JSON Compacto:** Aunque el YAML equivalente tiene menos caracteres que el JSON compacto (`2,579` vs. `2,641`), consume **más tokens (`755` vs. `728`)** porque los saltos de línea, los dos puntos seguidos de espacio y la indentación repetida fragmentan más tokens en `o200k_base`. Por ello, cuando los datos tienen jerarquías anidadas o esquemas heterogéneos (donde CSV no aplica), **JSON compacto (`minified`)** es más eficiente que YAML y JSON indentado.
* **Para logs largos de producción:** Elegiría un **formato tabular/lineal compacto delimitado por `|`** (ej. `timestamp | level | service | trace_id | message`) filtrando previamente campos de telemetría repetitivos, maximizando la cantidad de eventos que caben en la ventana de contexto sin degradar la precisión de recuperación del modelo.
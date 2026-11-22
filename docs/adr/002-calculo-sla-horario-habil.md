# ADR-002: Cálculo de SLA en Horario Hábil y Escalamiento Preventivo

- **Estado**: Aceptado
- **Fecha**: 2026-11-16
- **Autor(es)**: Equipo de Ingeniería IncidentOps
- **Componentes Afectados**: [`src/sla_calculator.py`, `src/models.py`]

---

## 1. Contexto y Problema

La función `evaluate_sla_status` en `src/sla_calculator.py` presenta dos defectos críticos que comprometen la confiabilidad operativa de IncidentOps antes del lanzamiento a producción:

1. **Cálculo uniforme 24/7 para todas las severidades**: Actualmente `elapsed_minutes` se obtiene mediante la resta directa en tiempo calendario continuo (`(end_time - incident.created_at).total_seconds() // 60`), ignorando el atributo `SLARule.operates_24x7`. De acuerdo con `SLA_POLICY_TABLE`, únicamente los incidentes críticos `P0` (60 min) y `P1` (240 min) operan bajo régimen 24/7 (`operates_24x7=True`). Los incidentes `P2` (480 min) y `P3` (1440 min) tienen `operates_24x7=False` y solo deben contabilizar minutos transcurridos dentro del horario hábil: **Lunes a Viernes de 08:00 a 18:00** (tope de 600 minutos hábiles por día; sábados y domingos acumulan 0 minutos).
2. **Apagado prematuro del escalamiento preventivo tras incumplimiento**: La expresión booleana de `requires_escalation` incluye la cláusula `and not is_breached`. En consecuencia, cuando un incidente no resuelto alcanza el 75% de su tiempo permitido (`escalation_threshold_ratio`), `requires_escalation` se activa en `True`, pero en cuanto supera el 100% (`is_breached=True`), `requires_escalation` vuelve silenciosamente a `False`, desactivando el protocolo de escalamiento precisamente cuando el SLA ya fue incumplido.

### Restricciones del Sistema

- **Cero dependencias externas**: El cálculo debe implementarse exclusivamente con la biblioteca estándar de Python (`datetime`, `time`, `timedelta`).
- **Determinismo y precisión temporal**: Se deben respetar las zonas horarias (`tzinfo`) de `created_at` y `end_time`, acumular el tiempo efectivo en segundos y truncar a minutos enteros (`int(total_seconds // 60)`) una única vez al finalizar.
- **Cobertura integral de casos borde**: Creación fuera de ventana (p. ej., viernes 18:30 evaluado lunes 08:30), apertura en sábado o domingo, cruce de múltiples fines de semana y eventos ocurridos íntegramente fuera de horario en un mismo día.

---

## 2. Opciones Consideradas

1. **Opción A — Simulación Iterativa Minuto a Minuto ($O(M)$)**:
   - *Ventajas*: Lógica sencilla de leer al avanzar un contador minuto a minuto verificando si el instante pertenece a Lunes–Viernes entre `08:00` y `18:00`.
   - *Desventajas*: Complejidad temporal $O(M)$ proporcional al total de minutos calendario entre creación y evaluación; degrada el rendimiento en incidentes abiertos por semanas o meses y puede introducir errores de redondeo con segundos parciales.

2. **Opción B — Fórmula Aritmética Cerrada ($O(1)$)**:
   - *Ventajas*: Tiempo de ejecución constante $O(1)$ independientemente de la antigüedad del incidente.
   - *Desventajas*: Alta complejidad ciclomática y fragilidad ante combinaciones de extremos (inicio antes de `08:00`, inicio después de `18:00`, inicio o cierre en fin de semana, y cálculo de semanas completas intermedias), elevando el riesgo de errores *off-by-one* y dificultando la auditoría del código.

3. **Opción C — Librerías Externas de Calendario Laboral (p. ej., `pandas`, `businesstime`)**:
   - *Ventajas*: Delegan el cálculo de ventanas laborales a bibliotecas especializadas de terceros.
   - *Desventajas*: Viola la restricción de cero dependencias externas e introduce sobrecarga innecesaria en el despliegue para una regla fija de lunes a viernes sin calendario dinámico de festivos.

4. **Opción D — Intersección por Intervalo Diario con Biblioteca Estándar ($O(D)$)**:
   - *Ventajas*: Complejidad temporal $O(D)$ lineal respecto al número de días calendario $D$ entre `created_at` y `end_time` (procesa años en microsegundos); emplea únicamente `datetime`, `time` y `timedelta`; resuelve todos los casos borde de forma uniforme mediante recorte (*clamping*) de intervalos diarios y acumulación exacta en segundos.
   - *Desventajas*: Requiere iterar día por día sobre el rango calendario (impacto despreciable en la práctica).

---

## 3. Decisión Arquitectónica

Se aprueba la **Opción D (Intersección por Intervalo Diario $O(D)$ con biblioteca estándar)** junto con la **corrección del predicado de escalamiento continuo**:

1. **Cálculo de `elapsed_minutes`**:
   - Si `end_time < incident.created_at`, se lanza `ValueError`.
   - Si `rule.operates_24x7` es `True` (`P0`, `P1`), se conserva la resta continua: `total_seconds = (end_time - incident.created_at).total_seconds()`.
   - Si `rule.operates_24x7` es `False` (`P2`, `P3`), se itera cada fecha calendario $d$ desde `incident.created_at.date()` hasta `end_time.date()`:
     - Si `d.weekday() >= 5` (sábado o domingo), el día aporta `0.0` segundos.
     - En días hábiles (`0 <= d.weekday() <= 4`), se construyen los límites `window_start = datetime.combine(d, time(8, 0), tzinfo=incident.created_at.tzinfo)` y `window_end = datetime.combine(d, time(18, 0), tzinfo=incident.created_at.tzinfo)`.
     - Se calcula la intersección efectiva `[max(incident.created_at, window_start), min(end_time, window_end)]` y se suma `max(0.0, (effective_end - effective_start).total_seconds())`.
   - Al finalizar, se trunca una sola vez: `elapsed_minutes = int(total_seconds // 60)`.

2. **Regla de Escalamiento Preventivo y Post-Incumplimiento**:
   - Se calcula `escalation_limit = int(rule.max_resolution_minutes * rule.escalation_threshold_ratio)` y `is_breached = elapsed_minutes > rule.max_resolution_minutes`.
   - Se elimina `not is_breached` de `requires_escalation`, quedando definido como:
     `requires_escalation = (incident.status != "RESOLVED" and elapsed_minutes >= escalation_limit)`.
   - De este modo, todo incidente abierto que alcance o supere el 75% de su SLA mantiene activo el escalamiento tanto en la fase preventiva (75%–100%) como tras incumplir el SLA ($> 100\%$).

```mermaid
flowchart TD
    A["Inicio: evaluate_sla_status(incident, reference_time)"] --> B["Obtener rule = SLA_POLICY_TABLE[severity]<br/>end_time = resolved_at o reference_time"]
    B --> C{"end_time < created_at?"}
    C -- "Sí" --> ERR["Lanzar ValueError"]
    C -- "No" --> D{"rule.operates_24x7?"}

    D -- "True (P0 / P1)" --> E["total_seconds = (end_time - created_at).total_seconds()"]
    D -- "False (P2 / P3)" --> F["Iterar día d desde created_at.date() hasta end_time.date()"]

    F --> G{"d.weekday() < 5?<br/>(Lunes a Viernes)"}
    G -- "No (Sáb / Dom)" --> H["Aporte del día = 0 s"]
    G -- "Sí" --> I["Recortar intervalo contra [08:00, 18:00]<br/>overlap = max(0, min(end_time, 18:00) - max(created_at, 08:00))"]
    H --> J{"Quedan días <= end_time.date()?"}
    I --> J
    J -- "Sí" --> F
    J -- "No" --> K["elapsed_minutes = int(total_seconds // 60)"]
    E --> K

    K --> L["remaining_minutes = allowed_minutes - elapsed_minutes<br/>is_breached = elapsed_minutes > allowed_minutes<br/>escalation_limit = int(allowed_minutes * threshold_ratio)"]
    L --> M{"status != 'RESOLVED' AND<br/>elapsed_minutes >= escalation_limit?"}
    M -- "Sí (Preventivo >=75% o Incumplido >100%)" --> N["requires_escalation = True"]
    M -- "No (Resuelto o <75%)" --> O["requires_escalation = False"]
    N --> P["Retornar SLAEvaluation"]
    O --> P
```

---

## 4. Consecuencias e Impacto

- **Positivas**:
  - **Precisión operativa**: Elimina falsos incumplimientos de SLA en incidentes `P2` y `P3` creados al cierre de la jornada o durante fines de semana.
  - **Continuidad de alertas**: Garantiza que ningún incidente abierto pierda la bandera `requires_escalation` al transicionar de alerta preventiva ($\ge 75\%$) a incumplimiento formal ($> 100\%$).
  - **Simplicidad y rendimiento**: Complejidad $O(D)$ altamente legible, determinista y sin nuevas dependencias en el proyecto.
- **Negativas / Trade-offs**:
  - La ventana hábil está fijada de lunes a viernes entre `08:00` y `18:00` según `SLA_POLICY_TABLE`; si en el futuro se requieren calendarios de días festivos por región, será necesario extender `SLARule` o inyectar un conjunto de fechas no laborables sin alterar la lógica de intersección diaria.
- **Verificación**:
  - Ejecución de pruebas unitarias automatizadas con `pytest` validando:
    1. Incidentes `P0` y `P1` contabilizando minutos continuos 24/7.
    2. Incidente `P2` creado viernes `18:30` y evaluado lunes `08:30` retornando exactamente `elapsed_minutes == 30`.
    3. Incidente `P2`/`P3` creado y evaluado dentro del mismo fin de semana retornando `elapsed_minutes == 0`.
    4. Incidente `P3` que cruza dos fines de semana completos descontando exactamente 600 minutos por cada día hábil completo.
    5. Transiciones de estado de escalamiento: `requires_escalation == False` al 74%, `requires_escalation == True` y `is_breached == False` al 75%, `requires_escalation == True` y `is_breached == True` al 105% mientras `status != "RESOLVED"`, y `requires_escalation == False` cuando `status == "RESOLVED"`.
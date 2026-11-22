# Especificación BDD — Hito 001: Triaje Multi-Interfaz

- **Hito**: H001 (`docs/ROADMAP.md`)
- **Caso de uso compartido**: `IncidentService.triage_incident(incident_id: str, raw_text: str) -> TriageResult`
- **Naturaleza**: Operación *stateless* (sin persistencia en base de datos).

---

## Contratos de Interfaz

### 1. Adaptador HTTP (FastAPI + Pydantic v2)
- **Endpoint**: `POST /api/v1/incidents/triage`
- **Entrada JSON**: `{"incident_id": "<str>", "raw_text": "<str>"}`
- **Respuesta exitosa (`200 OK`)**: JSON con todos los campos de `TriageResult` (`incident_id`, `severity`, `component`, `rationale`, `recommended_team`, `duplicate_group_key`, `consistency_ratio`).
- **Error de validación (`422 Unprocessable Entity`)**: Cuando `incident_id` o `raw_text` están ausentes, vacíos o contienen únicamente espacios en blanco (`.strip() == ""`).

### 2. Adaptador CLI (Typer)
- **Comando**: `triage --incident-id <str> --raw-text <str>`
- **Salida exitosa (código `0`)**: Imprime el mismo objeto `TriageResult` serializado en JSON por salida estándar (`stdout`).
- **Error de validación (código `1`)**: Cuando `incident_id` o `raw_text` están vacíos o contienen solo espacios, imprime mensaje de error y finaliza con código `1`.

---

## Escenarios BDD (`Given / When / Then`)

### Escenario 1: Caída crítica HTTP 502 en pasarela de pagos (HTTP)
- **Given** el servicio HTTP de IncidentOps está disponible y no requiere persistencia.
- **When** el cliente envía `POST /api/v1/incidents/triage` con:
  `{"incident_id": "INC-1001", "raw_text": "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta de crédito."}`
- **Then** la respuesta tiene estado `200 OK`
  **And** el cuerpo JSON contiene `severity = "P0"`, `component = "payments-gateway"`, `recommended_team = "Backend-Core"` y `duplicate_group_key = "payments-gateway:http-502"` (más `incident_id`, `rationale` y `consistency_ratio`).

### Escenario 2: Cuenta individual bloqueada mencionando "hoy" sin falso positivo P0 (HTTP)
- **Given** el servicio HTTP de IncidentOps está disponible.
- **When** el cliente envía `POST /api/v1/incidents/triage` con:
  `{"incident_id": "INC-1002", "raw_text": "He intentado ingresar a mi cuenta tres veces y ahora aparece bloqueada. Necesito acceder hoy mismo."}`
- **Then** la respuesta tiene estado `200 OK`
  **And** el cuerpo JSON contiene `severity = "P3"` (sin falso positivo `P0`) y `recommended_team = "Security-IAM"`.

### Escenario 3: Entradas vacías o con solo espacios en blanco (HTTP)
- **Given** el servicio HTTP de IncidentOps está disponible.
- **When** el cliente envía `POST /api/v1/incidents/triage` con `raw_text = "   "` o `incident_id = ""`
- **Then** la respuesta tiene estado `422 Unprocessable Entity`
  **And** no se ejecuta la clasificación de triaje ni se persiste ningún registro.

### Escenario 4: Paridad de comportamiento en CLI (Typer)
- **Given** la herramienta CLI de IncidentOps está disponible en terminal.
- **When** el operador ejecuta `triage --incident-id INC-1001 --raw-text "URGENTE: El gateway de pagos devuelve HTTP 502 Bad Gateway en todas las transacciones con tarjeta."`
- **Then** el comando finaliza con código de salida `0`
  **And** imprime por salida estándar un JSON válido con los mismos campos de `TriageResult`, incluyendo `severity = "P0"` y `recommended_team = "Backend-Core"`.

### Escenario 5: Validación de entradas vacías en CLI
- **Given** la herramienta CLI de IncidentOps está disponible en terminal.
- **When** el operador ejecuta `triage --incident-id "" --raw-text "   "`
- **Then** el comando imprime un mensaje de error descriptivo
  **And** finaliza con código de salida `1`.

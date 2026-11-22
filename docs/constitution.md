# Constitución del Proyecto — IncidentOps

Este documento establece los principios arquitectónicos, invariantes de dominio y reglas de gobernanza técnica de cumplimiento obligatorio para toda evolución de **IncidentOps** (`docs/ROADMAP.md`). A diferencia de `AGENTS.md` (guía operativa del estado actual), esta Constitución rige el diseño y la implementación de todos los hitos.

---

## 1. Dominio Determinista Único (Fuente Única de Verdad)

Toda regla de negocio reside exclusivamente en el núcleo de dominio y **nunca debe duplicarse ni reimplementarse** en adaptadores (REST, CLI, MCP) ni en consultas de persistencia:

- **Triaje determinista**: La clasificación de reportes se rige por reglas deterministas basadas en riesgo de seguridad, impacto (*blast radius*) y síntoma técnico subyacente, produciendo severidad, componente, equipo recomendado, justificación y clave de duplicados.
- **Severidades y ventanas de SLA**:
  - `P0`: 60 minutos — régimen **24/7**.
  - `P1`: 240 minutos — régimen **24/7**.
  - `P2`: 480 minutos — **horario hábil** (Lunes a Viernes, `08:00–18:00`).
  - `P3`: 1440 minutos — **horario hábil** (Lunes a Viernes, `08:00–18:00`).
- **Escalamiento preventivo y continuo**: El umbral de escalamiento es el **75%** (`0.75`) del tiempo permitido. Todo incidente no `RESOLVED` que alcance o supere dicho umbral mantiene `requires_escalation = True`, incluso tras superar el 100% del SLA (`is_breached = True`, conforme a `ADR-002`).
- **Equipos válidos (`TeamName`)**: Únicamente `Backend-Core`, `Platform-SRE`, `Data-DBA` y `Security-IAM`.
- **Estados válidos (`IncidentStatus`)**: Únicamente `OPEN`, `IN_PROGRESS`, `ESCALATION_REQUIRED` y `RESOLVED`.
- **Clave de agrupación de duplicados**: Formato canónico normalizado `<component>:<symptom_category>` en minúsculas y *kebab-case*.

---

## 2. Arquitectura Hexagonal (Puertos y Adaptadores — `ADR-003`)

La estructura del código debe respetar estrictamente la inversión de dependencias hacia el centro:

- **Núcleo de Dominio (`src/domain/`)**: Contiene entidades, tipos de valor y lógica determinista pura (triaje y cálculo de SLA). Tiene **cero dependencias** de frameworks web, CLI o motores de base de datos.
- **Capa de Aplicación (`src/application/`)**: Centraliza los casos de uso compartidos en `IncidentService` y define los puertos secundarios mediante `typing.Protocol`. Depende únicamente de `src/domain/`.
- **Adaptadores Primarios (`src/adapters/inbound/`)**: Exponen `IncidentService` hacia **API REST** y **CLI**, manteniendo el núcleo desacoplado y preparado para incorporar un futuro adaptador **MCP** sin duplicar lógica de negocio ni validaciones de dominio.
- **Adaptadores Secundarios (`src/adapters/outbound/`)**: Implementan los `Protocol` de `src/application/` de forma intercambiable (p. ej., repositorios SQLite o futuras bases relacionales dedicadas).

---

## 3. Gobernanza Técnica y Calidad

- **Runtime y gestor de dependencias**: Python `>=3.10` gestionado exclusivamente con `uv` (`pyproject.toml`, `uv.lock`).
- **Interfaces de entrada**:
  - **REST**: `FastAPI` + `Pydantic v2` para validación de esquemas y contratos HTTP.
  - **CLI**: `Typer` para comandos de terminal.
- **Persistencia**: `sqlite3` de la biblioteca estándar de Python, **sin ORMs pesados**. Cualquier cambio de motor de base de datos (como la transición a base relacional dedicada en `H004`) requiere un **ADR previo aceptado** antes de su implementación.
- **Especificación y pruebas**:
  - Toda nueva capacidad debe partir de especificaciones en formato **BDD (`Given / When / Then`)**.
  - Validación mediante pruebas de aceptación y unitarias automatizadas con **`pytest`**, ejecutables de forma determinista y sin infraestructura externa obligatoria para el dominio y la aplicación.

# ADR-003: Adopción de Arquitectura Hexagonal (Puertos y Adaptadores) para IncidentOps

- **Estado**: Aceptado
- **Fecha**: 2026-11-22
- **Autor(es)**: Equipo de Ingeniería IncidentOps

---

## 1. Contexto y Problema

El proyecto heredado de la Semana 1 (`src/models.py`, `src/triage_rules.py`, `src/sla_calculator.py`, `src/incident_repository.py`) mezcla la lógica pura de dominio con persistencia directa sobre `sqlite3` y ejecución por línea de comandos en bloques `__main__`.

De acuerdo con `docs/ROADMAP.md`, IncidentOps evolucionará a través de cuatro hitos que exigen:
1. Exponer las mismas capacidades de triaje, consulta de incidentes activos y ciclo de vida de forma simultánea desde múltiples canales de entrada (**web REST** y **terminal CLI**, además de eventuales integraciones como **MCP**).
2. Soportar la transición desde SQLite en desarrollo/pruebas hacia una base de datos relacional dedicada en contenedores (**H004**) sin reescribir la lógica de negocio ni las reglas deterministas de SLA y triaje.

La decisión estructural consiste en definir la topología de capas y la dirección de dependencias del sistema antes de implementar el primer hito.

---

## 2. Opciones Consideradas

1. **Opción A — Arquitectura en Capas Tradicional Acoplada a FastAPI y SQLite**:
   - *Ventajas*: Menor cantidad inicial de archivos y abstracciones; permite exponer endpoints REST y consultas SQL directamente desde controladores o servicios ligados al framework web y al driver de base de datos.
   - *Desventajas*: Acopla las reglas de negocio al ciclo de vida HTTP/FastAPI y al esquema SQLite concreto; duplicar o adaptar esa lógica para una interfaz CLI o un servidor MCP obliga a extraer código tardíamente; migrar a otro motor relacional en `H004` requiere intervenir múltiples módulos de servicio y pruebas unitarias.

2. **Opción B — Arquitectura Hexagonal (Puertos y Adaptadores)**:
   - *Ventajas*: Aísla el núcleo determinista (`src/domain/`) de cualquier framework web, CLI o motor de persistencia; centraliza los casos de uso en `src/application/` mediante `IncidentService` y contratos explícitos con `typing.Protocol` (puertos); permite conectar adaptadores de entrada (`src/adapters/inbound/` para REST, CLI y futuro MCP) y adaptadores de salida (`src/adapters/outbound/` para SQLite en memoria/archivo o base relacional dedicada) de forma intercambiable y testeable sin infraestructura externa.
   - *Desventajas*: Introduce mayor número de módulos e indirección inicial (definición de puertos, ensamblaje/inyección de dependencias en el punto de entrada y mapeo entre modelos de dominio y esquemas de transporte o persistencia).

---

## 3. Decisión Arquitectónica

Se aprueba la **Opción B — Arquitectura Hexagonal (Puertos y Adaptadores)** como estructura base de IncidentOps.

La regla fundamental es la **inversión de dependencias hacia el centro**:
- **`src/domain/`**: Contiene exclusivamente entidades, invariantes y lógica determinista pura (reglas de triaje, cálculo de SLA), sin importar librerías de red, CLI ni motores de base de datos.
- **`src/application/`**: Orquesta los casos de uso mediante `IncidentService` y define los puertos (`typing.Protocol`) que abstraen la persistencia y servicios externos. Depende únicamente de `src/domain/`.
- **`src/adapters/inbound/`**: Traduce invocaciones de canales externos (REST, CLI, futuro MCP) hacia `IncidentService`.
- **`src/adapters/outbound/`**: Implementa los puertos definidos por `src/application/` para motores concretos de persistencia (SQLite o base de datos relacional dedicada).

```mermaid
flowchart LR
    subgraph Inbound["Adaptadores de Entrada (src/adapters/inbound/)"]
        REST["API REST (Web)"]
        CLI["CLI (Terminal)"]
        MCP["MCP (Futuro)"]
    end

    subgraph App["Aplicación (src/application/)"]
        SVC["IncidentService"]
        PORTS["Puertos (typing.Protocol)"]
    end

    subgraph Domain["Dominio (src/domain/)"]
        ENT["Entidades y Lógica Determinista (SLA, Triaje)"]
    end

    subgraph Outbound["Adaptadores de Salida (src/adapters/outbound/)"]
        SQLITE["Repositorio SQLite"]
        RELDB["Repositorio Relacional Dedicado"]
    end

    REST --> SVC
    CLI --> SVC
    MCP --> SVC
    SVC --> ENT
    SVC --> PORTS
    SQLITE -. "implementa" .-> PORTS
    RELDB -. "implementa" .-> PORTS
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**:
  - **Multi-interfaz sin duplicación**: REST, CLI y un futuro servidor MCP invocan exactamente los mismos casos de uso en `IncidentService` con comportamiento idéntico.
  - **Portabilidad de persistencia**: Cambiar de SQLite a una base de datos relacional dedicada en `H004` se limita a añadir un adaptador en `src/adapters/outbound/` sin tocar `src/domain/` ni `src/application/`.
  - **Testabilidad determinista**: El dominio y los casos de uso pueden probarse en memoria mediante implementaciones ligeras de los `Protocol` sin levantar servidores web ni contenedores.
- **Negativas / Trade-offs**:
  - **Mayor ceremonia inicial**: Exige mantener la disciplina de no filtrar tipos de transporte (HTTP/CLI) ni detalles SQL hacia `domain` o `application`.
  - **Ensamblaje explícito**: Requiere un punto de composición que conecte los adaptadores concretos con `IncidentService` en tiempo de ejecución.

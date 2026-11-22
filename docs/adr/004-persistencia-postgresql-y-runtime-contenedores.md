# ADR-004: Persistencia Dual SQLite/PostgreSQL sin ORM y Runtime Multi-Contenedor

- **Estado**: Aceptado
- **Fecha**: 2026-11-22
- **Autor(es)**: Equipo de Ingeniería IncidentOps
- **Reemplaza a**: Parcialmente `ADR-001` (restricción de "solo `sqlite3` sin dependencias externas")

---

## 1. Contexto y Problema

IncidentOps nació con persistencia embebida sobre `sqlite3` para desarrollo local y pruebas rápidas en memoria (`ADR-001`). Al avanzar hacia operación productiva en contenedores (`H004` de `docs/ROADMAP.md`), el servicio requiere concurrencia multi-conexión, durabilidad externa al ciclo de vida del contenedor de aplicación y un chequeo real de conectividad operativa frente a una base de datos relacional dedicada.

La decisión estructural consiste en definir el motor de persistencia dedicada, la estrategia de acceso a datos y la topología de ejecución en contenedores manteniendo intacto el núcleo hexagonal (`ADR-003`) y la ejecución local/pruebas aisladas sobre SQLite.

---

## 2. Opciones Consideradas

1. **Opción A — SQLite embebido con volumen compartido en contenedor único, o adopción de ORM pesado (SQLAlchemy) sobre PostgreSQL**:
   - *Ventajas*: Mantener SQLite evita añadir drivers de red; adoptar un ORM como SQLAlchemy abstrae dialectos SQL automáticamente.
   - *Desventajas*: SQLite embebido limita la escalabilidad horizontal y acopla el almacenamiento al host del contenedor de API; por otro lado, introducir un ORM pesado contradice la simplicidad explícita de la Constitución, añade sobrecarga de mapeo/migraciones y diluye el control directo sobre consultas SQL optimizadas.

2. **Opción B — Persistencia Dual SQLite/PostgreSQL sin ORM (`psycopg[binary]`) en Topología Multi-Contenedor Docker Compose**:
   - *Ventajas*: Mantiene `sqlite3` para pruebas rápidas en memoria/archivo y habilita **PostgreSQL 16** (`postgres:16-alpine`) en producción mediante el driver nativo `psycopg[binary]` sin ORM; selecciona el adaptador secundario exclusivamente vía `DATABASE_URL` en `src/adapters/outbound/factory.py`; conserva marcas temporales ISO 8601 en columnas `TEXT` para garantizar paridad temporal exacta entre motores; y separa el runtime en dos servicios independientes (`api` + `db`) orquestados con Docker Compose.
   - *Desventajas*: Requiere mantener sincronizadas las consultas SQL parametrizadas en dos adaptadores secundarios (`sqlite3` usando `?` y `psycopg` usando `%s`) y gestionar la dependencia externa `psycopg[binary]` en el entorno.

---

## 3. Decisión Arquitectónica

Se aprueba la **Opción B — Persistencia Dual SQLite/PostgreSQL sin ORM (`psycopg[binary]`) en Topología Multi-Contenedor Docker Compose (`api` + `db postgres:16-alpine`)**.

- La capa de aplicación (`IncidentService`) y el puerto secundario (`IncidentRepositoryPort`) permanecen agnósticos al motor concreto.
- `DATABASE_URL` determina en tiempo de arranque qué adaptador secundario instancia la fábrica (`sqlite://...` → repositorio SQLite; `postgresql://...` → repositorio PostgreSQL con `psycopg[binary]`).
- Ambos motores almacenan marcas temporales ISO 8601 en `TEXT` para preservar paridad determinista sin discrepancias de zonas horarias implícitas.

```mermaid
flowchart LR
    subgraph Compose["Topología Multi-Contenedor (Docker Compose)"]
        API["Servicio api (FastAPI + IncidentService)"]
        DB["Servicio db (postgres:16-alpine)"]
    end

    SQLITE["SQLite (Desarrollo / Pruebas)"]
    FACTORY["outbound/factory.py (DATABASE_URL)"]

    API --> FACTORY
    FACTORY -- "postgresql://..." --> DB
    FACTORY -- "sqlite://..." --> SQLITE
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**:
  - **Desacoplamiento por puerto**: `src/domain/` y `src/application/` no sufren cambios al introducir PostgreSQL.
  - **Velocidad de pruebas y portabilidad productiva**: Las pruebas de aceptación locales siguen ejecutándose en milisegundos sobre SQLite aislado, mientras producción opera sobre `postgres:16-alpine` con conectividad real verificable.
  - **Control SQL directo**: Sin magia de ORMs, manteniendo consultas explícitas y trazables.
- **Negativas / Trade-offs**:
  - **Mantenimiento dual de SQL**: Cada nueva consulta en `IncidentRepositoryPort` debe implementarse tanto en el adaptador SQLite como en el adaptador PostgreSQL.
  - **Nueva dependencia de runtime**: Se incorpora `psycopg[binary]` en `pyproject.toml`, reemplazando parcialmente la restricción original de cero dependencias externas de BD de `ADR-001`.

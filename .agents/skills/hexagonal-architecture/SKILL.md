---
name: hexagonal-architecture
description: Reglas de Arquitectura Hexagonal (Puertos y Adaptadores), límites de importación entre capas, paridad REST/CLI y validación estática de fronteras con Ruff (TID251/TID252) para IncidentOps. Activar al diseñar, crear, mover o revisar módulos en src/.
---

# Arquitectura Hexagonal y Fronteras de Importación (`IncidentOps`)

Aplica estas reglas en todo cambio dentro de `src/` conforme a `ADR-003` y `.specify/memory/constitution.md`.

## 1. Reglas de Importación por Capa

| Capa | Permitido importar | Prohibido importar |
| :--- | :--- | :--- |
| `src/domain/` | Biblioteca estándar de Python y módulos de `src.domain` | Frameworks (`fastapi`, `pydantic`, `typer`), HTTP, BD (`sqlite3`), ORMs, `src.application`, `src.adapters` |
| `src/application/` | Biblioteca estándar de Python y `src.domain` | Frameworks (`fastapi`, `typer`), drivers de BD, ORMs, `src.adapters` |
| `src/adapters/inbound/` | `src.application`, `src.domain`, `src.adapters.outbound.factory` y su framework de transporte (`fastapi`/`pydantic` o `typer`) | Drivers de BD (`sqlite3`, etc.) o implementaciones concretas de repositorios directamente |
| `src/adapters/outbound/` | `src.application` (para implementar `IncidentRepositoryPort`), `src.domain` y driver de persistencia configurado | Adaptadores primarios (`src.adapters.inbound`), lógica de negocio o reglas de triaje/SLA |

## 2. Paridad Multi-Interfaz y Composición

- **Caso de uso único**: Todo adaptador primario (`REST` en `src/adapters/inbound/api/`, `CLI` en `src/adapters/inbound/cli.py`, o un futuro adaptador `MCP`) DEBE delegar en `IncidentService` (`src/application/services.py`).
- **Paridad REST / CLI**: Ambos canales deben producir resultados semánticamente equivalentes para la misma entrada, sin duplicar validaciones de dominio ni reglas de negocio en los adaptadores.
- **Inyección desacoplada**: Cuando un adaptador primario necesite instanciar `IncidentService` con persistencia, debe obtener el repositorio a través de `src.adapters.outbound.factory`, nunca importando repositorios concretos ni drivers directamente.

## 3. Validación Estática de Fronteras con Ruff

Las fronteras hexagonales se auditan estáticamente mediante Ruff (`TID251` *banned-api* y `TID252` *relative-imports*):

1. En `pyproject.toml`, habilitar en `[tool.ruff.lint]`:
   - `select = ["E4", "E7", "E9", "F", "TID"]`
   - `[tool.ruff.lint.flake8-tidy-imports]` con `ban-relative-imports = "parents"` (`TID252`).
2. Usar archivos jerárquicos `ruff.toml` en `src/domain/`, `src/application/` y `src/adapters/inbound/` con `extend = "../../pyproject.toml"` (o ruta relativa equivalente a la raíz) y `[lint.flake8-tidy-imports.banned-api]` (`TID251`) bloqueando los imports prohibidos de cada capa.
3. Ejecutar siempre antes de dar por cerrada una tarea:
   ```bash
   uv run ruff check src/
   ```

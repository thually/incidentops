---
name: bdd-acceptance
description: Guía para redactar escenarios BDD (Given/When/Then) estilo Dan North en spec.md con vocabulario de negocio y mapearlos 1:1 a pruebas test_bdd_* con TestClient y CliRunner sobre almacenamiento aislado. Activar al especificar funcionalidades o escribir pruebas de aceptación.
---

# Especificación BDD y Pruebas de Aceptación (`IncidentOps`)

## 1. Redacción de Escenarios BDD en `spec.md` (Estilo Dan North)

Cada criterio de aceptación debe expresarse en lenguaje ubicuo de negocio y operaciones:

- **Estructura obligatoria**:
  - `Given` (Contexto inicial observable del sistema o del operador).
  - `When` (Acción o evento externo sobre el canal web o terminal).
  - `Then` (Resultado verificable, estado de negocio o respuesta esperada).
- **Regla de abstracción**:
  - Usa términos del dominio (*incidente*, *severidad*, *equipo responsable*, *ventana hábil*, *duplicado*, *alerta de escalamiento*).
  - **Prohibido** filtrar detalles de implementación en `spec.md`: no menciones nombres de clases Python (`IncidentService`, `TriageResult`), módulos (`src/...`), ni nombres de tablas o columnas SQL.

## 2. Mapeo 1:1 a Pruebas `test_bdd_*` en `tests/`

Cada escenario de `spec.md` debe corresponder exactamente a una prueba de aceptación en `tests/`:

1. **Nomenclatura**: Prefijo `test_bdd_<escenario>` (p. ej. `test_bdd_p0_payment_gateway_triage`), documentando en el docstring el identificador del escenario de `spec.md`.
2. **Estructura interna**: Comentar las fases `# Given`, `# When`, `# Then` reflejando fielmente los pasos de la especificación.
3. **Canales de prueba**:
   - **HTTP (REST)**: Usar `fastapi.testclient.TestClient` sobre la factoría `create_app()`.
   - **CLI (Terminal)**: Usar `typer.testing.CliRunner` invocando la aplicación Typer.
   - Validar paridad de resultados entre ambos canales cuando aplique.
4. **Almacenamiento aislado**:
   - Cada prueba debe ejecutarse sobre almacenamiento limpio y aislado (`tmp_path` de `pytest` o base en memoria por test), sin compartir estado ni contaminar archivos de datos locales.
   - Ejecutar la verificación completa con:
     ```bash
     uv run pytest -v
     ```

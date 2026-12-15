---
name: qa-test-auditor
description: Auditoría de calidad de pruebas y TDD guiado por contratos para detectar pruebas engañosas (Reward Hacking), cubrir casos borde reales y garantizar cobertura genuina >= 80% sobre el núcleo de negocio (src/domain/ y src/application/).
---

# Auditor de Calidad de Pruebas (`qa-test-auditor`)

Usa esta skill al diseñar, ampliar o auditar suites de pruebas automatizadas (`pytest`) para evitar inflación artificial de cobertura y asegurar verificación real de contratos y reglas de negocio.

## 1. Flujo TDD Guiado por Contratos

1. **Especificación primero:** parte siempre del contrato público, invariantes de dominio, tablas de políticas (p. ej., SLA 24/7 vs. horario hábil L–V `08:00–18:00`, umbrales de escalamiento al 75%, reglas de enrutamiento) y excepciones esperadas (`ValidationError`, `IncidentNotFoundError`, `RuntimeError`, etc.).
2. **Casos borde en RED antes de tocar producción:** escribe pruebas que ejerciten límites exactos (fronteras de horario, fines de semana, zonas horarias naive/aware, cadenas vacías o solo espacios, `limit <= 0`, repositorios no configurados, duplicados vs. únicos) antes de modificar código de producción.
3. **Ejecución offline y determinista:** las pruebas de núcleo de negocio (`src/domain/` y `src/application/`) no deben depender de red, relojes inestables ni llamadas a LLMs externos; usa marcas temporales fijas y dobles ligeros únicamente en los puertos secundarios (`IncidentRepositoryPort`, `IncidentSemanticSearchPort`, `DuplicateDetectorPort`, `TriageClassifierPort`).

## 2. Auditoría Anti-Reward Hacking (4 Señales de Prueba Engañosa)

Antes de aprobar cualquier archivo de pruebas, audita cada test contra estas 4 señales de alarma y corrige cualquier defecto:

1. **Aserciones vacías o triviales:** rechaza pruebas que solo validan `assert res is not None`, `assert isinstance(res, dict)` o `assert True` sin verificar valores exactos de negocio (`elapsed_minutes`, `is_breached`, `requires_escalation`, `severity`, `recommended_team`, `duplicate_group_key`, `is_duplicate`, `duplicate_of`).
2. **Mocks que reemplazan la lógica bajo prueba:** nunca mockees funciones puras de `src/domain/` ni métodos internos de `IncidentService` para hacer pasar un test. Sustituye únicamente puertos de E/S externos (BD, pgvector, LLM).
3. **Ausencia de casos límite e inválidos:** exige cobertura explícita de entradas inválidas, valores en la frontera exacta (p. ej., `elapsed == allowed`, `elapsed == allowed + 1`, `elapsed == 75%`, `reference_time < created_at`, `severity` inválida, `repository=None`, `semantic_store=None`).
4. **Insensibilidad a mutaciones de negocio:** pregúntate para cada test: *"Si invierto `>` por `>=`, cambio `operates_24x7`, altero un umbral o rompo una rama `elif`, ¿falla este test?"*. Si seguiría pasando, la prueba es débil y debe fortalecerse con aserciones específicas.

## 3. Umbral de Cobertura Real

- Mide siempre sobre el núcleo de negocio con:
  ```bash
  uv run pytest -v --cov=src/domain --cov=src/application --cov-report=term-missing --cov-fail-under=80
  ```
- Exige cobertura genuina **≥ 80%** en `src/domain/` y `src/application/` respaldada por aserciones de comportamiento verificables, nunca mediante pruebas infladas ni llamadas sin aserciones.

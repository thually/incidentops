---
name: adr-writer
description: Estándar MADR estricto para redactar Registros de Decisiones Arquitectónicas (ADR) inmutables en docs/adr/. Activar al evaluar o documentar una decisión arquitectónica estructural y difícil de revertir.
---

# Redacción de ADRs en Formato MADR Estricto (`IncidentOps`)

Al redactar un nuevo ADR en `docs/adr/NNN-<slug>.md`, cumple estas reglas sin excepción:

1. **Plantilla obligatoria**: Reutiliza exactamente la estructura de `docs/adr/000-template.md` (`Estado`, `Fecha`, `Autor(es)` y `Reemplaza a` / `Reemplazado por` cuando aplique).
   - **Prohibido** incluir secciones de `Componentes Afectados` con enlaces frágiles a archivos o viñetas tácticas de comandos/verificación.
2. **Alcance único e inmutable (*append-only*)**:
   - Registra **exactamente 1 sola decisión arquitectónica estructural y difícil de revertir** por archivo.
   - Nunca sobrescribas ADRs previos aceptados; si una decisión cambia, crea un nuevo ADR indicando `Reemplaza a: ADR-XXX` (parcial o totalmente).
3. **Opciones reales**:
   - Compara al menos **2 opciones arquitectónicas reales** con ventajas y desventajas auténticas (sin opciones de relleno o *strawmen*).
4. **Diagrama Mermaid estructural (opcional)**:
   - Incluye un diagrama Mermaid **únicamente** si clarifica capas, fronteras o topología de componentes.
   - **Prohibido** usar diagramas de flujo `if/else` algorítmicos.
5. **Separación estricta de responsabilidades**:
   - **Prohibido** duplicar criterios funcionales o escenarios BDD de `spec.md`, así como listas de archivos o tareas de `plan.md` / `tasks.md`.

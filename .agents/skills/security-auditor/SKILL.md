---
name: security-auditor
description: Auditoría sistemática de seguridad para módulos Python, APIs HTTP, servidores MCP y agentes LLM/RAG bajo STRIDE y OWASP Top 10 / OWASP LLM. Activar al analizar fronteras de confianza, modelar amenazas, diseñar pruebas negativas o evaluar vectores de Prompt Injection, RAG Poisoning y Excessive Agency.
---

# Auditor de Seguridad de Software y Agentes IA (`security-auditor`)

Usa esta skill para auditar cualquier módulo, endpoint, servidor MCP o agente LLM/RAG de forma reutilizable y estructurada, manteniendo intactas las fronteras arquitectónicas del proyecto.

## 1. Superficies y Fronteras de Confianza a Inspeccionar

Evalúa sistemáticamente cada punto donde datos externos o no confiables cruzan una frontera de confianza:

1. **Prompts y Agentes LLM / RAG (OWASP LLM01 — Prompt Injection directo e indirecto):**
   - Verifica si entradas de usuario (`title`, `raw_text`, parámetros) o contextos recuperados desde bases vectoriales/RAG (`pgvector`, historial de incidentes, documentos externos) se interpolan sin saneamiento ni delimitadores estructurales (`<untrusted_...>`).
   - Detecta riesgo de **Indirect RAG Poisoning**: registros históricos envenenados que inyectan instrucciones al recuperarse en tiempo de consulta.
   - Comprueba si existen guardrails deterministas post-LLM que impidan degradar decisiones críticas de seguridad o suprimir alertas legítimas.
2. **Herramientas y Servidores MCP (OWASP LLM06 — Excessive Agency / Confused Deputy):**
   - Verifica principio de mínimo privilegio: separación entre operaciones de lectura y escritura, y existencia de modos de solo lectura configurables (p. ej., variables de entorno como `INCIDENTOPS_MCP_READONLY`).
   - Verifica que los textos provenientes de fuentes externas devueltos al cliente/host MCP incluyan advertencias explícitas de contenido no confiable (`untrusted_content_warning`) para prevenir inyección indirecta hacia el agente consumidor.
3. **APIs HTTP, Contenedores y Código Estático (STRIDE / OWASP Top 10):**
   - Control de acceso/autenticación, límites de tamaño de payload, validación estricta de entrada y manejo opaco de errores (sin filtrar trazas internas ni secretos).
   - Principio de mínimo privilegio en contenedores (usuario no-root) y revisión estática de patrones inseguros (`ruff --select S`).
4. **Trazabilidad y No Repudio (STRIDE — Repudiation):**
   - Verifica si las decisiones de agentes y la activación de guardrails quedan registradas con metadatos auditables (sin filtrar secretos) para inspección post-incidente.

## 2. Formato Estructurado de Hallazgos

Para cada vulnerabilidad detectada, reporta de forma concisa:

- **Vector / ID:** identificador del vector y categoría STRIDE + OWASP (p. ej., `STRIDE: Tampering & Spoofing / OWASP LLM01`).
- **Severidad:** `Crítica` | `Alta` | `Media` | `Baja`.
- **Ubicación:** archivo y función/nodo exacto donde entra o se amplifica el riesgo.
- **Escenario de abuso:** entrada maliciosa o condición concreta que demuestra el fallo.
- **Mitigación recomendada:** remediación concreta respetando la arquitectura por capas (p. ej., guardrails y controles de protocolo en adaptadores, manteniendo `src/domain/` puro y agnóstico de LLMs/frameworks).

## 3. Protocolo Eval-Driven & Test-Driven de Seguridad (RED -> GREEN)

1. **Fase RED (Antes):** antes de modificar código de producción, propone y construye casos adversariales reproducibles (datasets de evaluación para agentes LLM y pruebas negativas unitarias/integración para fronteras deterministas como MCP o API).
2. **Controles Benignos (Anti Over-Blocking):** acompaña toda suite adversarial con controles benignos (casos positivos y negativos legítimos) para verificar que las defensas no degraden la utilidad real del sistema.
3. **Fase GREEN (Después):** tras remediar en la capa correspondiente, re-ejecuta exactamente los mismos evals y pruebas negativas para verificar mejora cuantitativa Antes vs. Después y evidencia en trazas.

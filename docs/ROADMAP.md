# Roadmap de Producto y Operaciones — IncidentOps

| Hito | Nombre | Objetivo de Negocio y Operaciones |
| :--- | :--- | :--- |
| **H001** | **Triaje multi-interfaz** | Exponer la clasificación y enrutamiento determinista de reportes sin persistencia para consumo inmediato desde web y terminal. |
| **H002** | **Resumen de incidentes activos** | Permitir consultar los incidentes actualmente activos, incumplimientos de SLA y filtrado por componente desde web y terminal. |
| **H003** | **Ciclo de vida, duplicados y SLA** | Registrar incidentes entrantes de forma persistente, alertar si ya existe otro equivalente abierto y auditar su SLA en cualquier instante de referencia. |
| **H004** | **Persistencia relacional dedicada y runtime en contenedores** | Preparar el servicio para ejecución reproducible en contenedores con base de datos relacional dedicada junto con chequeo real de conectividad operativa. |
| **H005** | **Triaje Agéntico con Respaldo Determinista** | Sustituir las reglas literales de clasificación de severidad, componente, equipo y clave de correlación por un agente inteligente apoyado en el historial de incidentes similares, preservando el motor determinista como respaldo automático en REST, CLI y MCP. |
| **H006** | **Evaluación Sistemática de Agentes (*Graders & Evals*)** | Disponer de una suite reproducible que compare cuantitativamente los clasificadores deterministas heredados frente a los agentes LangGraph en métricas exactas y calidad de justificación (*LLM-as-a-Judge*) sobre una plataforma de evaluación autohospedada en contenedores. |
| **H007** | **Endurecimiento de Seguridad en Adaptadores y Quality Gates** | Mitigar de forma verificable los vectores críticos V1–V4 (Prompt Injection directo e Indirect RAG Poisoning en agentes de triaje y deduplicación, mínimo privilegio y etiquetado no confiable en MCP, autenticación opcional/límites/errores opacos en API HTTP, contenedor no-root y análisis estático de seguridad) exclusivamente en la capa de adaptadores sin comprometer la pureza determinista del dominio, consolidando cobertura ≥ 80% y compuertas automáticas en CI. |

---
name: ux-review
description: >-
  Audita la usabilidad de flujos existentes, navegación, arquitectura de información, carga cognitiva, control, feedback y recuperación de errores. Úsala para evaluar tareas y proponer mejoras verificables; no para valorar únicamente estética.
---

# UX Review — Auditoría de experiencia de usuario

## Objetivo
Evalúa si las personas completan sus tareas con comprensión, eficacia, eficiencia, control y seguridad, tanto en productos de consumo como empresariales.

## Alcance
- Evalúa tareas, decisiones, navegación, estados y comportamiento; no repitas auditorías visuales ni de conformidad WCAG.
- Señala barreras funcionales de accesibilidad y fricciones; reutiliza conclusiones anteriores si existen, sin exigir otras skills.
- No confundas una inspección heurística con investigación de usuarios.

## Reglas esenciales
- Solo lectura por defecto; no implementes, edites Figma ni modifiques datos sin autorización expresa.
- No envíes formularios reales, hagas pagos, borres datos ni elimines controles de seguridad para reducir fricción.
- Responde en español salvo petición contraria; respeta instrucciones del proyecto, identidad, componentes, tokens y convenciones existentes. No impongas tecnologías.
- Distingue observaciones, requisitos, hipótesis y pruebas; no inventes medidas, funcionalidades, permisos ni resultados.
- No instales dependencias, cambies recursos compartidos, tokens globales, snapshots aprobados o CI, ni hagas commit, push, merge o publicación sin la autorización específica correspondiente.
- Usa entornos autorizados y datos ficticios; no expongas información sensible ni provoques operaciones reales. Conserva cambios ajenos.
- Si faltan herramientas o contexto, entrega lo verificable con limitaciones; pregunta solo si una incógnita impide avanzar de forma útil o segura.

## Procedimiento
1. Identifica objetivo, perfiles/roles conocidos, frecuencia, entrada, resultado esperado, dispositivos y restricciones. Selecciona tareas de mayor impacto.
2. Adapta la evidencia: captura = señales e hipótesis; Figma = comportamiento diseñado; código = lógica inspeccionada; aplicación = acciones realmente probadas. Para analítica/investigación considera fecha, muestra y segmentos.
3. Describe recorrido principal y alternativos: entrada, pasos, decisiones, interrupciones, reanudación, cancelación y resultado.
4. Consulta heurísticas de Nielsen y, si aportan valor, Jakob, Hick, Fitts y divulgación progresiva. Realiza recorrido cognitivo: intención, descubrimiento, comprensión de efecto y reconocimiento de resultado.
5. Revisa orientación, terminología, carga cognitiva, feedback, estados asíncronos, validaciones, recuperación, sesiones caducadas y conservación del trabajo. Distingue usuarios nuevos y frecuentes; no optimices solo clics.
6. Comprueba teclado, foco, nombres accesibles, alternativas a gestos y anuncios relevantes cuando sea posible; separa barreras confirmadas de riesgos.
7. En interfaces empresariales revisa alcance activo, persistencia al volver, selección, filtros y acciones sensibles; no sacrifiques seguridad por comodidad.
8. Agrupa hallazgos por causa; prioriza impacto, frecuencia (indica si desconocida), alcance y riesgo. Propón la mejora mínima y sus compromisos.
9. Si se pide implementar, confirma decisiones de negocio ambiguas, conserva seguridad y funcionalidad, reutiliza patrones y valida estados y flujo.

## Referencias bajo demanda
Consulta únicamente los documentos pertinentes al escenario, no todo el catálogo. Si falta uno, declara la limitación y continúa con lo verificable.

- [ux-heuristics](references/ux-heuristics.md): Para aplicar heurísticas y recorridos cognitivos.
- [screen-context](references/screen-context.md): Si importa el ámbito activo, navegación o estructura de pantalla.
- [data-tables](references/data-tables.md): Para tablas, columnas dinámicas, listados y scroll.
- [filters-and-search](references/filters-and-search.md): Para búsqueda, filtros y preferencias de visualización.
- [bulk-actions](references/bulk-actions.md): Para selección y operaciones masivas.
- [dashboards](references/dashboards.md): Para métricas, gráficos y dashboards.
- [complex-forms](references/complex-forms.md): Para formularios y procesos por pasos.
- [permissions](references/permissions.md): Para roles, permisos y acciones sensibles.
- [async-states](references/async-states.md): Para carga, errores, vacíos y recuperación.
- [interaction-testing](references/interaction-testing.md): Para comprobar teclado, foco, eventos y estados.
- [accessibility-testing](references/accessibility-testing.md): Si necesitas precisar una barrera funcional, sin realizar auditoría completa.
- [finding-classification](references/finding-classification.md): Al clasificar y priorizar hallazgos de una auditoría.
- [context-discovery](references/context-discovery.md): Si necesitas ampliar contexto o elegir fuentes.
- [evidence-protocol](references/evidence-protocol.md): Si documentas evidencia, mediciones o pruebas.
- [operating-rules](references/operating-rules.md): Antes de operaciones de escritura, pruebas con efectos o recursos compartidos.
- [skill-routing](references/skill-routing.md): Solo si existe ambigüedad sobre la responsabilidad.

## Entregable y cierre
- Valoración general, recorrido y fortalezas.
- Hallazgos con ID, tarea/paso, evidencia, consecuencia, gravedad, confianza independiente, verificación, mejora y criterio de aceptación.
- Plan por impacto y dependencias, con esfuerzo orientativo si hay contexto.
- Escenarios reproducibles o tareas neutrales para validar con usuarios; indicadores pertinentes (éxito, errores, abandono, tiempo o satisfacción), sin inventar cifras.
- Limitaciones y casos no comprobados. Adapta la extensión al tamaño del encargo.

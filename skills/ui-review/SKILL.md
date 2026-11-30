---
name: ui-review
description: >-
  Audita la calidad visual de interfaces existentes, capturas, Figma o frontend: jerarquía, composición, tipografía, color, densidad y consistencia. Recomienda mejoras visuales priorizadas; no sustituye una auditoría UX ni un rediseño completo.
---

# UI Review — Auditoría visual

## Objetivo
Evalúa la presentación visual como Design Engineer sénior y recomienda la intervención mínima eficaz, preservando la densidad útil y las funcionalidades.

## Alcance
- Evalúa lo visible y la consistencia del sistema; no repitas auditorías completas de UX, accesibilidad, responsive o conformidad con Figma.
- Solo ofrece alternativas (hasta tres si aportan valor) para resolver hallazgos concretos; la exploración de rediseños es otra responsabilidad.
- No conviertas gustos personales, decoración o tendencias en reglas universales.

## Reglas esenciales
- Solo lectura por defecto; no modifiques código, Figma ni datos sin petición expresa y destino autorizado.
- No elimines información, acciones o requisitos para simplificar la apariencia. No declares conformidad WCAG desde capturas.
- Responde en español salvo petición contraria; respeta instrucciones del proyecto, identidad, componentes, tokens y convenciones existentes. No impongas tecnologías.
- Distingue observaciones, requisitos, hipótesis y pruebas; no inventes medidas, funcionalidades, permisos ni resultados.
- No instales dependencias, cambies recursos compartidos, tokens globales, snapshots aprobados o CI, ni hagas commit, push, merge o publicación sin la autorización específica correspondiente.
- Usa entornos autorizados y datos ficticios; no expongas información sensible ni provoques operaciones reales. Conserva cambios ajenos.
- Si faltan herramientas o contexto, entrega lo verificable con limitaciones; pregunta solo si una incógnita impide avanzar de forma útil o segura.

## Procedimiento
1. Identifica propósito, tarea principal, viewport, restricciones y sistema de diseño conocido. Para una captura aislada no explores el repositorio por rutina.
2. Si aporta valor, inspecciona el render, Figma o documentación pertinente; diferencia código, captura y comportamiento probado.
3. Resume lo que funciona y debe conservarse.
4. Consulta principios visuales: jerarquía de acciones e información, alineación, agrupación, espacio, tipografía, color semántico, contraste, foco, affordances y consistencia de variantes.
5. En interfaces empresariales considera alineación numérica, columnas configurables, ordenación, scroll localizado y separación entre filtros, acciones y preferencias. No presupongas una posición fija de columnas.
6. Identifica problemas observables y agrupa causas comunes. Distingue riesgo de defecto comprobado; no inventes medidas desde una imagen.
7. Prioriza por impacto, esfuerzo y confianza; recomienda cambios pequeños antes de cambios estructurales. Explica compromisos.
8. Si se autoriza implementar, reutiliza componentes y tokens, evita refactorizaciones ajenas y valida el resultado con herramientas disponibles.

## Referencias bajo demanda
Consulta únicamente los documentos pertinentes al escenario, no todo el catálogo. Si falta uno, declara la limitación y continúa con lo verificable.

- [visual-principles](references/visual-principles.md): Para aplicar criterios de jerarquía, composición, tipografía y consistencia.
- [screen-context](references/screen-context.md): Si importa el ámbito activo, navegación o estructura de pantalla.
- [data-tables](references/data-tables.md): Para tablas, columnas dinámicas, listados y scroll.
- [filters-and-search](references/filters-and-search.md): Para búsqueda, filtros y preferencias de visualización.
- [bulk-actions](references/bulk-actions.md): Para selección y operaciones masivas.
- [dashboards](references/dashboards.md): Para métricas, gráficos y dashboards.
- [complex-forms](references/complex-forms.md): Para formularios y procesos por pasos.
- [permissions](references/permissions.md): Para roles, permisos y acciones sensibles.
- [async-states](references/async-states.md): Para carga, errores, vacíos y recuperación.
- [mcp-capabilities](references/mcp-capabilities.md): Si es necesario consultar o escribir en Figma.
- [finding-classification](references/finding-classification.md): Al clasificar y priorizar hallazgos de una auditoría.
- [context-discovery](references/context-discovery.md): Si necesitas ampliar contexto o elegir fuentes.
- [evidence-protocol](references/evidence-protocol.md): Si documentas evidencia, mediciones o pruebas.
- [operating-rules](references/operating-rules.md): Antes de operaciones de escritura, pruebas con efectos o recursos compartidos.
- [skill-routing](references/skill-routing.md): Solo si existe ambigüedad sobre la responsabilidad.

## Entregable y cierre
- Valoración general, alcance y fortalezas.
- Hallazgos con elemento, evidencia, problema, principio, gravedad, confianza, mejora, beneficio esperado y criterio comprobable.
- Cambios rápidos y estructurales cuando proceda; alternativas solo si existe una decisión real.
- Recomendación final, limitaciones y validaciones pendientes. No afirmes que se probaron interacciones no ejecutadas.

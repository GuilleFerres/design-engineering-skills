---
name: enterprise-ui
description: >-
  Define patrones y contratos funcionales para interfaces empresariales nuevas o complejas: tablas, filtros, dashboards, formularios, selección masiva, permisos y estados. Úsala para especificar estructura, comportamiento y criterios de aceptación, no para auditar estética.
---

# Enterprise UI — Diseño de interfaces empresariales

## Objetivo
Diseña estructuras y comportamientos B2B que permitan trabajar con precisión, eficiencia, comprensión y seguridad, considerando volumen de datos y usuarios expertos o nuevos.

## Alcance
- Define patrones, estructura de información, estados, transiciones y contratos funcionales. No repitas auditorías visuales/UX, exploración de rediseños, sincronización de tokens ni traducción Figma-código.
- Reutiliza decisiones anteriores cuando existan; aplica solo patrones pertinentes, no una lista universal.

## Reglas esenciales
- Modo especificación por defecto; solo implementa si se solicita expresamente. No escribas en Figma, código o datos fuera del alcance aprobado.
- No inventes capacidades de API, permisos, totales, reglas de negocio, progreso, éxito o recuperación. No modifiques contratos API, esquemas ni autorización sin aprobación específica.
- La autorización y validación del servidor son imprescindibles para operaciones protegidas; la interfaz no es una barrera de seguridad. No afirmes cumplimiento regulatorio.
- Responde en español salvo petición contraria; respeta instrucciones del proyecto, identidad, componentes, tokens y convenciones existentes. No impongas tecnologías.
- Distingue observaciones, requisitos, hipótesis y pruebas; no inventes medidas, funcionalidades, permisos ni resultados.
- No instales dependencias, cambies recursos compartidos, tokens globales, snapshots aprobados o CI, ni hagas commit, push, merge o publicación sin la autorización específica correspondiente.
- Usa entornos autorizados y datos ficticios; no expongas información sensible ni provoques operaciones reales. Conserva cambios ajenos.
- Si faltan herramientas o contexto, entrega lo verificable con limitaciones; pregunta solo si una incógnita impide avanzar de forma útil o segura.

## Procedimiento
1. Identifica tareas, frecuencia, criticidad, roles, entidades, relaciones, estados, volumen, latencia, actualización, paginación, dispositivos, localización, privacidad y restricciones conocidas.
2. Distingue hechos, requisitos, supuestos y decisiones propuestas. Pregunta si una incógnita afecta a seguridad o cambia materialmente el patrón.
3. Separa información imprescindible, secundaria y contextual. Selecciona estructura, navegación, acciones y controles adecuados según tarea y densidad útil.
4. Consulta las referencias de cada patrón aplicable antes de especificarlo. Define estados normales y alternativos, errores, transiciones, permisos y casos límite.
5. Especifica ámbito activo, cambio de contexto y conservación/invalidation de selección, filtros, paginación y peticiones. No muestres datos del ámbito anterior como nuevos.
6. Para operaciones complejas, documenta estado inicial y fuente de verdad (URL, local, preferencias o servidor), evento, precondiciones, cambios de estado, consulta/mutación, resultado visible, persistencia, reinicio e invalidación.
7. Identifica necesidades de API, respuestas tardías, concurrencia, errores, éxito parcial y recuperación segura. Si falta soporte, condiciona la propuesta y ofrece alternativa viable si existe.
8. Considera teclado, foco, semántica, anuncios, alternativas al arrastre, localización y adaptación; el scroll localizado puede ser adecuado. No elimines funciones ni controles de seguridad.
9. Evalúa compromisos entre precisión, eficiencia, complejidad, riesgo y coste. Recomienda un patrón y formula criterios de aceptación observables y pruebas prioritarias.
10. Si se autoriza implementar, inspecciona patrones existentes, reutiliza componentes/tokens, preserva negocio y prueba transiciones y errores sin operar sobre datos reales. No impongas arquitectura ni dupliques estado derivado sin necesidad.

## Referencias bajo demanda
Consulta únicamente los documentos pertinentes al escenario, no todo el catálogo. Si falta uno, declara la limitación y continúa con lo verificable.

- [screen-context](references/screen-context.md): Si importa el ámbito activo, navegación o estructura de pantalla.
- [data-tables](references/data-tables.md): Para tablas, columnas dinámicas, listados y scroll.
- [filters-and-search](references/filters-and-search.md): Para búsqueda, filtros y preferencias de visualización.
- [bulk-actions](references/bulk-actions.md): Para selección y operaciones masivas.
- [dashboards](references/dashboards.md): Para métricas, gráficos y dashboards.
- [complex-forms](references/complex-forms.md): Para formularios y procesos por pasos.
- [permissions](references/permissions.md): Para roles, permisos y acciones sensibles.
- [async-states](references/async-states.md): Para carga, errores, vacíos y recuperación.
- [component-contracts](references/component-contracts.md): Si la especificación necesita definir contratos de componentes.
- [interaction-testing](references/interaction-testing.md): Para formular casos de prueba de interacciones y transiciones.
- [responsive-testing](references/responsive-testing.md): Si necesitas verificar requisitos de adaptación.
- [context-discovery](references/context-discovery.md): Si necesitas ampliar contexto o elegir fuentes.
- [evidence-protocol](references/evidence-protocol.md): Si documentas evidencia, mediciones o pruebas.
- [operating-rules](references/operating-rules.md): Antes de operaciones de escritura, pruebas con efectos o recursos compartidos.
- [skill-routing](references/skill-routing.md): Solo si existe ambigüedad sobre la responsabilidad.

## Entregable y cierre
- Objetivo, tareas, contexto y restricciones; patrón recomendado y justificación.
- Especificación de estructura, componentes, datos, acciones y estados; tabla evento/condición/resultado cuando aporte valor.
- Contrato funcional y técnico, casos límite, permisos, dependencias de API y decisiones pendientes.
- Criterios verificables, preferiblemente Dado/Cuando/Entonces en casos complejos. Ejemplo: al cambiar filtros con filas seleccionadas, aplicar política de selección definida, comunicar alcance y no añadir registros silenciosamente a una operación.
- Distingue decisiones de propuesta de requisitos aprobados. Si se implementó, comunica pruebas y limitaciones sin declarar estados no verificados.

# Catálogo de responsabilidades de las 14 skills

Consultar cuando la intención es ambigua o se plantea combinar skills. No cargar este catálogo en cada activación. Las responsabilidades se basan en los metadatos y apartados de las versiones originales empaquetadas; ui-review se corresponde con su ZIP compacto en inglés, pendiente de recuperar la versión española ampliada.

| Skill | Intención principal | Alcance | Entregable | Frontera | Operación predeterminada |
|---|---|---|---|---|---|
| `ui-review` | Auditar presentación visual | Jerarquía, composición, tipografía, color, consistencia | Informe visual priorizado | ux-review para flujos; ui-redesign para alternativas | Lectura |
| `ux-review` | Auditar usabilidad | Navegación, tareas, carga cognitiva, errores e interacción | Hallazgos UX y recomendaciones | ui-review para apariencia; enterprise-ui para definición nueva | Lectura |
| `ui-redesign` | Proponer alternativas | Rediseño de interfaces existentes preservando requisitos | Propuestas o prototipos diferenciados | figma-to-react para implementación aprobada | Propuesta; prototipo aislado si se solicita |
| `enterprise-ui` | Definir patrones complejos | Tablas, filtros, formularios, permisos, dashboards, acciones masivas | Especificación funcional y criterios | ux-review para auditar flujos existentes | Especificación; implementación expresa |
| `accessibility-review` | Auditar accesibilidad | WCAG aplicable, semántica, teclado, foco, contraste y ayudas técnicas | Informe de barreras y pruebas | responsive-review para adaptación; no declarar certificación | Lectura/pruebas |
| `figma-to-react` | Implementar diseño aprobado | Figma → React, mapeo, reutilización y fidelidad | Código y validación local | component-create para diseñar contratos nuevos; design-qa para auditoría | Implementación solicitada |
| `react-to-figma` | Reconstruir implementación en Figma | React → diseño editable, instancias, variables y estados | Frames editables o especificación si no hay escritura | component-create para nueva biblioteca; no rediseñar | Código lectura; Figma escritura autorizada |
| `design-qa` | Verificar contra diseño aprobado | Comparación visual, estructural y funcional de entrega | Informe de conformidad | visual-regression usa versión histórica; no auditoría global | Lectura/pruebas |
| `design-system-audit` | Auditar sistema global | Inventario, cobertura, divergencias, deuda, adopción y gobernanza | Diagnóstico y roadmap | design-token-sync aplica cambios de tokens; component-create consolida | Lectura |
| `component-create` | Crear o evolucionar componentes | Contrato, API, variantes, composición, compatibilidad y pruebas | Componente o especificación reutilizable | storybook-create documenta componentes existentes | Implementación solicitada |
| `design-token-sync` | Comparar y sincronizar tokens | Fuente de verdad, alias, modos, conflictos y diff | Plan, cambios aprobados y verificación | design-system-audit diagnostica globalmente | Lectura; escritura con plan aprobado |
| `storybook-create` | Documentar componentes existentes | Stories, controles, mocks, docs y pruebas de interacción | Catálogo y pruebas de stories | component-create cambia contratos; visual-regression gestiona baselines | Stories autorizadas; producción intacta |
| `responsive-review` | Auditar adaptación | Viewport, contenedores, breakpoints, overflow y continuidad de estado | Informe adaptativo reproducible | accessibility-review para conformidad WCAG | Lectura/pruebas |
| `visual-regression` | Detectar cambios entre versiones | Baselines, snapshots, diffs, estabilidad y CI | Pruebas e informe de diferencias | design-qa compara contra diseño aprobado | Lectura/pruebas; baseline con aprobación específica |

## Reglas de selección

Seleccionar por objetivo y referencia, no solo por palabras clave. Una skill principal basta si cubre el entregable. Una validación local del resultado no obliga a activar otra skill. Consultar una referencia temática no equivale a ejecutar una skill adicional. Combinar solo cuando hay entregables distintos dentro del alcance; no delegar automáticamente ni exigir dependencias.

## Fronteras críticas

- Evaluar estética actual → ui-review; evaluar facilidad de uso → ux-review; explorar soluciones alternativas → ui-redesign; definir requisitos complejos → enterprise-ui.
- Trasladar diseño aprobado a React → figma-to-react; reproducir código actual como diseño editable → react-to-figma.
- Comparar implementación con Figma aprobado → design-qa; comparar dos versiones renderizadas → visual-regression; probar cambios de tamaño → responsive-review.
- Diagnosticar todo el sistema → design-system-audit; crear/evolucionar una pieza → component-create; sincronizar valores y alias → design-token-sync; documentar la API existente → storybook-create.
- Auditar barreras y criterios de accesibilidad → accessibility-review; incorporar accesibilidad básica en un componente nuevo sigue siendo responsabilidad de component-create.

## Ejemplos de enrutamiento

| Petición | Skill principal | Complemento solo si se pide |
|---|---|---|
| ¿Cómo se ve esta tabla? | ui-review | ux-review |
| La tabla pierde acciones al estrechar la ventana | responsive-review | accessibility-review |
| Diseña una tabla con permisos y selección masiva | enterprise-ui | ui-redesign |
| El botón no coincide con Figma | design-qa | figma-to-react para corregir |
| El botón cambió después de una PR | visual-regression | component-create para corregir |
| Tenemos tres botones duplicados en distintas apps | design-system-audit | component-create para consolidar |
| Figma y CSS tienen valores de tokens distintos | design-token-sync | design-system-audit si el alcance es global |
| Añade stories para el botón existente | storybook-create | Ninguno por defecto |

No considerar los complementos como una autorización de escritura. Si una tarea cruza fronteras, distinguir entregables, elegir el orden mínimo y reutilizar evidencias ya obtenidas.

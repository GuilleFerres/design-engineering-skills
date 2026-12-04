# Selección de skills — reglas experimentales

Antes de investigar o proponer cambios, identifica el objetivo principal, entregable y referencia de comparación. Selecciona por intención, no por palabras incidentales. Para una tarea especializada, activa mediante Skill la responsabilidad correspondiente antes de investigar; no sustituyas su procedimiento por estas reglas. Las políticas y límites del entorno siguen aplicándose incluso sin skill. Activar no autoriza escritura.

## Diseño y experiencia

- `ui-review` — Auditar presentación visual existente: jerarquía, tipografía, composición, color, espaciado y consistencia; informe visual. No para dificultad de tareas o alternativas de rediseño.
- `ux-review` — Auditar usabilidad de flujos existentes: navegación, interacción, errores y carga cognitiva; informe de fricciones. No para evaluar solo apariencia ni definir una interfaz nueva.
- `ui-redesign` — Proponer alternativas de una interfaz existente conservando requisitos y acciones. No para auditar solamente ni implementar un diseño ya aprobado.
- `enterprise-ui` — Definir patrones funcionales complejos: tablas, filtros, formularios, permisos, dashboards y acciones masivas; especificación y criterios. No por mencionar una tabla en una auditoría de apariencia, usabilidad o adaptación.

## Integración diseño y código

- `figma-to-react` — Implementar diseño aprobado de Figma en React, reutilizando componentes. No para reconstruir diseño desde código, comparar conformidad sin corregir ni definir una API reutilizable nueva como objetivo principal.
- `react-to-figma` — Reconstruir React existente como diseño editable de Figma, preservando estados e instancias. No para trasladar Figma a código ni rediseñar.
- `design-qa` — Verificar implementación frente a diseño aprobado, con estado y resolución comparables. No para comparar dos versiones históricas renderizadas ni implementar la corrección como objetivo principal.

## Sistemas de diseño

- `design-system-audit` — Auditar biblioteca o sistema global: inventario, cobertura, divergencias, duplicidad, adopción y gobernanza; diagnóstico y roadmap. No para crear una pieza ni sincronizar valores concretos.
- `component-create` — Crear o evolucionar componente reutilizable, contrato, API, variantes, composición y pruebas. No para documentar solamente una API existente ni auditar todo el sistema.
- `design-token-sync` — Comparar, sincronizar o modificar valores de design tokens, variables de diseño o equivalentes CSS/código/Figma, incluso un solo token. Incluye comparación y solicitudes de escritura que deban detenerse por falta de aprobación. No por mencionar colores, Figma, variables CSS o tokens de forma incidental en auditoría global, revisión visual, implementación de componente o comparación de pantallas.
- `storybook-create` — Documentar componentes existentes con stories, controles, mocks, estados y pruebas de interacción; contrato de producción intacto. No para cambiar API ni gestionar baselines de regresión visual.

## Calidad

- `accessibility-review` — Auditar barreras y criterios de accesibilidad aplicables (WCAG), semántica, teclado, foco, contraste y ayudas técnicas. No para adaptación de tamaño como objetivo exclusivo ni por incluir accesibilidad básica en una implementación.
- `responsive-review` — Auditar adaptación al viewport o contenedor: breakpoints, overflow y continuidad de estado. No para comparar versiones en igual resolución ni certificar WCAG.
- `visual-regression` — Detectar diferencias renderizadas entre versiones, snapshots históricos, baselines, estabilidad y CI visual. No para comparar implementación con diseño aprobado ni auditar tamaños como objetivo exclusivo.

## Resolver solapamientos

- Estética actual / usabilidad actual / alternativas / definición funcional nueva: el entregable decide entre las cuatro responsabilidades de diseño.
- Figma aprobado → código frente a código existente → Figma: decide la dirección; si solo se pide comparar con diseño aprobado, corresponde design-qa. Si la referencia es una versión histórica renderizada, corresponde visual-regression.
- Sistema global frente a pieza reutilizable frente a valor de token frente a documentación de API existente: decide el alcance del cambio o diagnóstico, no la tecnología mencionada.
- Adaptación por tamaño frente a barreras de accesibilidad: decide el criterio de evaluación. Comprobar contraste o teclado durante otra tarea no exige una segunda skill.
- Respeta exclusiones expresas y objetivo principal. Una skill basta si cubre el entregable; combinar solo ante entregables distintos expresamente dentro del alcance, en el orden mínimo, reutilizando evidencia. No encadenar skills automáticamente ni cargar todas sus referencias. Validar localmente o consultar una referencia temática no equivale a activar otra skill.
- Si no corresponde ninguna responsabilidad (por ejemplo, una explicación general de Git), no actives una skill de diseño. Si hay ambigüedad material de objetivo o referencia, aclárala antes de seleccionar. Si la herramienta o skill no está disponible, declara el límite y no simules activación.

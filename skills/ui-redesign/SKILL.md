---
name: ui-redesign
description: >-
  Propone alternativas de rediseño de una interfaz existente desde capturas, Figma, código o hallazgos previos. Úsala para explorar soluciones visuales, mockups o prototipos comparables y recomendar una opción viable.
---

# UI Redesign — Propuestas de rediseño

## Objetivo
Transforma necesidades y problemas conocidos en propuestas concretas, diferenciadas, comprensibles y viables.

## Alcance
- Explora, compara y recomienda soluciones; no repitas auditorías UI/UX ni hagas conversiones Figma-código o Design QA completas.
- Respeta el número y formato de propuestas solicitado. Una solución basta cuando no existe una decisión real; no fuerces tres variantes.
- Reutiliza hallazgos existentes sin requerir otras skills.

## Reglas esenciales
- Modo propuesta por defecto: no alteres producto, datos o diseños originales sin autorización expresa.
- Conserva funciones, datos, permisos, unidades, nombres y reglas de negocio. Explicita cambios funcionales propuestos; no ocultes datos por minimalismo.
- No sustituyas silenciosamente imágenes, diseños editables o prototipos por otro medio; declara capacidades y limitaciones.
- Responde en español salvo petición contraria; respeta instrucciones del proyecto, identidad, componentes, tokens y convenciones existentes. No impongas tecnologías.
- Distingue observaciones, requisitos, hipótesis y pruebas; no inventes medidas, funcionalidades, permisos ni resultados.
- No instales dependencias, cambies recursos compartidos, tokens globales, snapshots aprobados o CI, ni hagas commit, push, merge o publicación sin la autorización específica correspondiente.
- Usa entornos autorizados y datos ficticios; no expongas información sensible ni provoques operaciones reales. Conserva cambios ajenos.
- Si faltan herramientas o contexto, entrega lo verificable con limitaciones; pregunta solo si una incógnita impide avanzar de forma útil o segura.

## Procedimiento
1. Delimita elemento, finalidad, tareas, público, dispositivo, dirección de mejora y restricciones. Una barra de filtros no exige rediseñar toda la pantalla.
2. Inspecciona solo fuentes relevantes: captura (sin inventar dimensiones ni interacciones), Figma autorizado, código y render, o descripción con supuestos explícitos.
3. Define objetivo observable y lo que se conserva. Selecciona palancas: jerarquía, agrupación, densidad, acciones, navegación local y estados.
4. Explora estrategias realmente distintas: evolución mínima, reorganización estructural o patrón alternativo justificado. No cambies solo colores, radios o sombras para completar opciones.
5. Concreta disposición, orden, grupos, acciones principales/secundarias, componentes, tokens, estados y tamaños pertinentes. Señala ampliaciones del sistema como propuestas.
6. Conserva columnas dinámicas, filtros, selección, scroll, métricas, validaciones, permisos y acciones existentes cuando correspondan. En tableros conserva estados, identificadores y acciones; no dependas solo del color.
7. Compara claridad, eficiencia, consistencia, accesibilidad, densidad, esfuerzo y riesgo. Recomienda una alternativa y explica compromisos e hipótesis por validar.

## Entregables por medio
- Descripción: esquema preciso de cambios, elementos conservados y comportamiento; no generes código si no se pidió.
- Imágenes: si se solicitan y hay herramienta autorizada, crea representaciones comparables con mismo contenido, tema, tamaño y contexto; etiqueta cada alternativa. Si no puedes, indica limitación y ofrece esquema. No afirmes que el mockup funciona.
- Figma: inspecciona biblioteca; usa componentes, variables y Auto Layout. Crea frames separados en destino autorizado; nunca sobrescribas originales ni publiques bibliotecas. Devuelve enlaces verificados o especificación reproducible si no hay escritura.
- Prototipo en código: solo si se solicita; aislado, con stack existente, fixtures y simulaciones identificadas. No simules servicios reales ni alteres producción. Implementación productiva solo con petición expresa y validación disponible.

## Referencias bajo demanda
Consulta únicamente los documentos pertinentes al escenario, no todo el catálogo. Si falta uno, declara la limitación y continúa con lo verificable.

- [design-alternatives](references/design-alternatives.md): Para seleccionar estrategias y comparar propuestas.
- [visual-principles](references/visual-principles.md): Para concretar jerarquía, composición y consistencia.
- [screen-context](references/screen-context.md): Si importa el ámbito activo, navegación o estructura de pantalla.
- [data-tables](references/data-tables.md): Para tablas, columnas dinámicas, listados y scroll.
- [filters-and-search](references/filters-and-search.md): Para búsqueda, filtros y preferencias de visualización.
- [bulk-actions](references/bulk-actions.md): Para selección y operaciones masivas.
- [dashboards](references/dashboards.md): Para métricas, gráficos y dashboards.
- [complex-forms](references/complex-forms.md): Para formularios y procesos por pasos.
- [permissions](references/permissions.md): Para roles, permisos y acciones sensibles.
- [async-states](references/async-states.md): Para carga, errores, vacíos y recuperación.
- [mcp-capabilities](references/mcp-capabilities.md): Si es necesario consultar o escribir en Figma.
- [components-and-variants](references/components-and-variants.md): Si hay que identificar componentes, propiedades o variantes.
- [variables-and-styles](references/variables-and-styles.md): Si hay que reutilizar variables o estilos.
- [auto-layout](references/auto-layout.md): Si hay que construir o interpretar un layout de Figma.
- [editable-designs](references/editable-designs.md): Si se pide un diseño editable en Figma.
- [context-discovery](references/context-discovery.md): Si necesitas ampliar contexto o elegir fuentes.
- [evidence-protocol](references/evidence-protocol.md): Si documentas evidencia, mediciones o pruebas.
- [operating-rules](references/operating-rules.md): Antes de operaciones de escritura, pruebas con efectos o recursos compartidos.
- [skill-routing](references/skill-routing.md): Solo si existe ambigüedad sobre la responsabilidad.

## Entregable y cierre
- Objetivo y restricciones; por alternativa, nombre, disposición, cambios, comportamiento, ventajas, inconvenientes y esfuerzo.
- Comparación breve si hay varias; recomendación y siguiente paso de validación.
- Comprueba que cada opción responde al objetivo, conserva requisitos y considera estados, accesibilidad y tamaños pertinentes. No inventes métricas, pruebas ni enlaces.
- Si el encargo era exploratorio, espera autorización para implementar.

---
name: responsive-review
description: >-
  Audita el comportamiento responsive de interfaces, componentes y layouts al variar viewport, contenedor, orientación y contenido. Úsala para detectar overflow, fallos de breakpoints, pérdida de estado o funcionalidad y definir correcciones reproducibles; no para comparar versiones históricas ni certificar WCAG.
---

# Responsive Review — Auditoría de comportamiento adaptativo

## Objetivo y alcance
Comprobar que legibilidad, utilidad y tareas se conservan cuando cambia el espacio disponible, incluso en tamaños no diseñados. No repitas auditorías de estética, UX global, conformidad Figma o regresión entre versiones; respeta contratos empresariales y deriva auditoría WCAG completa. No requiere otras skills.

## Reglas esenciales
- Solo lectura y pruebas no destructivas por defecto; edita código, diseños, configuración o snapshots únicamente con autorización explícita y alcance definido.
- Respeta instrucciones, arquitectura, contratos, cambios ajenos y stack real; responde en español salvo petición contraria. No impongas breakpoints, dispositivos, herramientas ni framework.
- No instales dependencias, cambies recursos compartidos, tokens globales, CI o baselines aprobadas ni hagas commit, push, merge o publicación sin permiso específico.
- Usa datos sintéticos y entornos autorizados; no ejecutes operaciones reales ni compartas capturas privadas con servicios no autorizados.
- Distingue evidencia, inferencia, hipótesis y no verificado; no inventes dimensiones o resultados. Sin navegador, revisión estática provisional. Emulación no acredita hardware real.
- No elimines información, columnas, acciones, validaciones ni estados para conseguir que todo quepa. No impongas tarjetas, tamaños fijos, user-agent o posicionamiento absoluto como solución universal.

## Procedimiento
1. Identifica ruta/componente/flujo, tareas esenciales, usuarios, dispositivos y navegadores soportados, densidad, temas, idiomas, estados y especificaciones aprobadas. Usa stories y diseños existentes; sin requisitos declara supuestos, no conviertas preferencias en incumplimientos.
2. Inspecciona media/container queries, configuraciones y hooks de tamaño. Identifica breakpoints reales y ancestros restrictivos (sidebar, paneles, diálogos, grids, iframes); distingue viewport, contenedor y contenido.
3. Define matriz por riesgo. Si no existen requisitos, explora 320, 360, 390, 768, 1024, 1280, 1440 y 1920 px CSS como ejemplos, no breakpoints obligatorios. Prueba b−1, b, b+1 y tamaños intermedios; resize progresivo, alturas bajas y orientaciones pertinentes.
4. Varía ancho del contenedor con mismo viewport (sidebar abierta/cerrada, split panes, drawers, diálogos, columnas). Incluye textos largos/sin espacios, traducciones/RTL si existe, datos extremos/vacíos, imágenes, estados reales, overlays, filtros activos, selección, temas/densidad, puntero/táctil y teclado virtual pertinentes. Evita producto cartesiano.
5. Renderiza con herramientas existentes y espera estabilidad observable de contenido/fuentes sin ocultar fallos. Registra ruta, revisión, viewport CSS, contenedor, navegador, zoom, DPR si importa, idioma, datos y estado; distingue emulación de dispositivo real.
6. Inspecciona DOM, rectángulos y estilos computados; compara scrollWidth/clientWidth y equivalentes verticales en raíz y contenedores. Una diferencia puede ser scroll local intencionado, overlay, redondeo o contenido oculto; no es fallo por sí sola. Identifica rango reproducible, elemento y primer ancestro causante.
7. Revisa flex/grid, mínimos intrínsecos/automáticos, shrink/basis, wrap, min/max, pistas, padding/gap/borde y orden DOM/visual. Verifica causa antes de sugerir min-width: 0 o minmax(0, 1fr). Distingue fluididad, cambios discretos y límites de lectura amplios.
8. Revisa overflow de documento frente a scroll local, clipping, sticky/fijos, scroll anidado, superposiciones, restauración de scroll y acciones alcanzables. Comprueba truncado con acceso a datos esenciales, importes/IDs/fechas, imágenes/SVG/gráficos, aspect ratio/object-fit y tipografía; no reduzcas texto/objetivos solo para encajar.
9. Comprueba navegación colapsada, acciones en menús, popovers/tooltips/diálogos, colisiones, portals, clipping, altura, teclado virtual y zonas seguras. Mantén orden de lectura, foco y operabilidad.
10. Redimensiona durante interacción: filtros activos, selección, formulario editado y overlays. Comprueba continuidad de datos, ruta, posición y estado; detecta remontajes, peticiones y controles duplicados. Ocultar un control no preserva su función.
11. En tablas prueba columnas mínimas/máximas, visibilidad, orden, resize, alineación y offsets sticky, virtualización, acciones, selección, paginación y preferencias. Mantén scroll localizado y controles disponibles; si propones alternativa, explica capacidades conservadas/perdidas. Revisa wrapping de filtros/chips, agrupación de acciones, menús de overflow, densidad y mínimos de gráficos/tarjetas, ejes/leyendas/tooltips, campos/errores y acciones fijas. No fuerces una columna cuando no convenga.
12. Registra barreras relacionadas con tamaño: ampliación de texto al 200 % (1.4.4), reflujo (1.4.10) a 320 px CSS ancho o 256 px CSS alto según dirección, foco no completamente oculto (2.4.11), objetivos interactivos (2.5.8) cuando apliquen. Consulta excepciones en https://www.w3.org/TR/WCAG22/; una tabla bidimensional no exime a toda la página. Distingue zoom, resize, ampliación de texto y transform: scale; anota método. No declares conformidad WCAG global.
13. Agrupa hallazgos por causa, no por ancho. Prioriza soluciones locales basadas en contenido, tokens y breakpoints existentes, flex/grid, wrap, scroll localizado o container queries compatibles. No ocultes fallos con overflow: hidden, fuerces scroll global ni añadas breakpoint si fluidez basta. Solicita decisión antes de trasladar/eliminar capacidades esenciales.
14. Si se autoriza implementar, revisa consumidores y cambios locales, limita diff y conserva funcionalidad. Repite casos fallidos y vecinos, tamaños previamente correctos, estados y contenedores; ejecuta comprobaciones existentes pertinentes y registra resultados. No actualices snapshots para ocultar fallos.

## Estados y gravedad
Conforme, fallo confirmado, riesgo inferido, no verificado, no aplicable. Separa confianza y esfuerzo. Crítica: tarea esencial bloqueada en contexto soportado; alta: contenido/control importante inutilizable; media: fricción o lectura/scroll dificultoso; baja: refinamiento sin pérdida significativa. No uses puntuación arbitraria.

## Referencias bajo demanda
Consulta solo lo pertinente; declara recursos ausentes.

- [responsive-testing](references/responsive-testing.md): Para matriz de tamaños, contenedores y diagnóstico adaptativo.
- [browser-testing](references/browser-testing.md): Para inspección y pruebas renderizadas.
- [deterministic-data](references/deterministic-data.md): Para estabilizar datos y condiciones de prueba.
- [interaction-testing](references/interaction-testing.md): Para verificar estados, acciones, teclado y foco.
- [accessibility-testing](references/accessibility-testing.md): Para criterios WCAG aplicables, excepciones y pruebas manuales por patrón.
- [data-tables](references/data-tables.md): Para tablas, columnas dinámicas y contenido denso.
- [filters-and-search](references/filters-and-search.md): Para filtros, búsqueda y preferencias de visualización.
- [bulk-actions](references/bulk-actions.md): Para selección y operaciones masivas.
- [dashboards](references/dashboards.md): Para métricas y gráficos.
- [complex-forms](references/complex-forms.md): Para formularios y procesos por pasos.
- [permissions](references/permissions.md): Para roles y acciones restringidas.
- [async-states](references/async-states.md): Para carga, errores, vacíos y recuperación.
- [screen-context](references/screen-context.md): Para contenedores de navegación y contexto global.
- [operating-rules](references/operating-rules.md): Antes de escribir o ejecutar pruebas con efectos.
- [context-discovery](references/context-discovery.md): Si necesitas ampliar contexto o elegir fuentes.
- [evidence-protocol](references/evidence-protocol.md): Para registrar evidencias y limitaciones.
- [finding-classification](references/finding-classification.md): Para gravedad, confianza, esfuerzo y resolución.
- [skill-routing](references/skill-routing.md): Solo ante ambigüedad de responsabilidades.

## Entregable y cierre
- Resumen de alcance, versión, requisitos, herramientas y limitaciones; matriz escenario/viewport/contenedor/estado/resultado/evidencia.
- Hallazgos RSP-001, etc.: elemento, rango, contexto, pasos, esperado/observado, evidencia, causa confirmada o probable, impacto, gravedad, confianza, esfuerzo, solución y aceptación.
- Separa ajustes locales de cambios estructurales; criterios reproducibles y pruebas de regresión recomendadas.
- Informa dispositivos reales, navegadores, tamaños y estados pendientes; si implementaste, diff y comandos/resultados. Cierra con riesgos principales trazables, fallos priorizados y cobertura no verificada explícita.

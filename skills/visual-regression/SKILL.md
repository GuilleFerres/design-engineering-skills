---
name: visual-regression
description: >-
  Diseña, ejecuta y mantiene pruebas de regresión visual entre versiones de interfaces: snapshots, baselines aprobadas, diferencias, estabilidad, cobertura y CI/CD. Úsala para detectar cambios visuales inesperados o proponer actualización de referencias; no para validar contra Figma ni aceptar snapshots automáticamente.
---

# Visual Regression — Pruebas de regresión visual

## Objetivo y alcance
Proteger estabilidad visual mediante comparación reproducible de implementación actual con referencia histórica de implementación revisada. No sustituye QA frente a diseño aprobado, auditorías UI/UX/WCAG, pruebas funcionales ni análisis responsive general. Reutiliza stories/evidencias; no exige otras skills.

## Modos y reglas esenciales
- Diagnóstico predeterminado: lectura y pruebas no destructivas autorizadas. Planificación: propuesta sin editar. Implementación: pruebas/configuración expresamente solicitadas. Revisión: propuesta de altas, cambios o bajas de snapshots. Actualización: solo tras aprobación explícita de diferencias concretas y alcance. Reverificación: repetir y documentar.
- Una petición de pruebas no autoriza crear, sustituir, aprobar o eliminar baselines. No ejecutes actualización global; comprueba el comportamiento de la herramienta ante referencia ausente y usa modo seguro/rutas temporales autorizadas.
- Respeta instrucciones, permisos, cambios ajenos y stack/versiones reales; responde en español salvo petición contraria. No instales dependencias, descargues navegadores, actives servicios de pago, cambies CI o permisos, publiques artefactos, apruebes PR ni hagas commit, push o merge sin autorización específica.
- Usa fixtures sintéticos y entornos autorizados; no ejecutes operaciones destructivas en producción ni transfieras capturas, código, credenciales o datos sensibles a terceros no autorizados.
- No inventes capturas, métricas, tolerancias, comandos, causas ni resultados; no ocultes diferencias mediante máscaras extensas, umbrales arbitrarios, recortes o reintentos ilimitados. Sin render, diagnóstico estático o plan; no declares ejecución.

## Procedimiento
1. Inspecciona superficie (componente/story/ruta/flujo), cambios, rama/commit/PR, consumidores, scripts, lockfile, herramientas y CI, versiones de navegador/SO/fuentes, temas/idiomas/viewports/DPR, presupuesto, almacenamiento y políticas de datos. Prefiere stack existente; no presupongas comparación nativa ni servicios.
2. Identifica baseline, escenario, revisión, entorno, procedencia y aprobación; existencia no equivale a validez. No uses main automáticamente. Si falta, prepara candidata separada solo si está autorizado; no la trates como aprobada ni afirmes regresión histórica. Si reconstruyes versión previa, usa entorno aislado que preserve rama y cambios locales. Declara referencias obsoletas o desconocidas.
3. Diseña cobertura por riesgo: componentes aislados, composiciones y rutas críticas; variantes/estados reales (normal, vacío, carga estable, error, disabled, foco, hover, selección, overlays), temas, idiomas, contenedores y contenido extremo. Evita producto cartesiano; amplía consumidores representativos ante cambios transversales. Registra matriz ID, ruta/story, estado, datos, tema, idioma, navegador, viewport, DPR, prioridad.
4. Iguala entorno, SO/motor/fuentes/recursos, viewport/DPR/escala/zoom/orientación/contenedor, locale/zona horaria/formatos, datos/orden/fechas/semillas, sesión/flags/permisos, scroll/foco/puntero y estado. Estabiliza animaciones, transiciones, cursor e imágenes sin ocultar objetivo. Espera condiciones observables (datos, fuentes, elemento, recursos); no sleeps o network idle como única garantía.
5. Usa fixtures/mocks existentes sin sustituir el comportamiento evaluado. Aísla efectos externos. Ante inestabilidad repite de forma acotada y registra patrón; no escondas flakiness.
6. Elige captura de componente, región o pantalla según riesgo de composición; no recortes overflow relevante. Obtén referencia, actual, diff/superposición, dimensiones, entorno, métrica y configuración cuando existan. Si dimensiones difieren, comprueba layout/configuración; no redimensiones automáticamente.
7. Distingue tolerancia cromática por píxel, cantidad y proporción de píxeles diferentes; no las confundas ni uses porcentaje global para gravedad. Respeta política existente; justifica tolerancias por ruido reproducible y riesgo. Estabiliza antes de enmascarar; máscaras mínimas idénticas en ambas versiones, solo contenido dinámico ajeno al objetivo. Registra motivo/propietario si procede; no relajes umbrales ni elimines pruebas para pasar CI.
8. Investiga cada diferencia con referencia/actual/diff, reproducción equivalente, cambios de código, DOM y estilos cuando existan. Separa causas confirmadas de hipótesis (tokens, tipografía, variantes, CSS, layout, recursos, entorno, fixtures). Agrupa causa común conservando escenarios.
9. Si se pide implementar pruebas, usa versiones y convenciones verificadas, nombres estables, selectores semánticos y fixtures. En Playwright, si admite expect(page/locator).toHaveScreenshot(), comprueba opciones, proyectos, rutas y comportamiento ante ausencia de snapshot; visibilidad no garantiza estabilidad. Reutiliza stories y servicios existentes; no dupliques plataforma sin justificación.
10. Antes de actualizar referencia, muestra diferencia/causa/escenarios/revisión y evidencia previa, actual y diff (o ausencia); confirma decisión aprobada y enumera archivos concretos a crear/sustituir/retirar. Revalida referencia y alcance, obtén aprobación explícita antes de escribir; si cambian, revisa plan. No retires referencia sin confirmar escenario retirado o reemplazado con autorización.
11. Tras actualización autorizada, repite pruebas, revisa diff y conserva trazabilidad a referencia anterior; deja diferencias no aprobadas pendientes. No modifiques baselines ajenas ni aceptes todas por fallo.
12. Para CI autorizado, fija entorno, navegador/fuentes/dependencias; separa fallo visual, infraestructura y referencia ausente. Usa política de ramas/referencias real, cobertura dirigida PR y amplia según riesgo, artefactos autorizados con retención/acceso, revisión humana y política de bloqueo/excepciones acordada. Paraleliza/caché solo sin alterar render. Un job ordinario no sustituye automáticamente la baseline ni convierte fallo en aprobado.
13. Reverifica escenarios afectados, consumidores y nuevas diferencias; comprueba baselines no autorizadas intactas. Si falta herramienta, entorno o evidencia, registra estado parcial y pasos pendientes.

## Clasificación de resultados
- Sin diferencias relevantes dentro de política; cambio intencionado pendiente de aprobación; regresión confirmada; diferencia no clasificada.
- Ruido/inestabilidad; referencia ausente u obsoleta; error de infraestructura; no verificado; cambio aceptado con autorización trazable.
- Gravedad independiente del número de píxeles: crítica (tarea esencial/información u operación crítica comprometida), alta (contenido/acción/coherencia importante), media (deterioro significativo sin bloqueo), baja (detalle limitado). Separa confianza, causa y resolución. No equipares diferencia a regresión.

## Referencias bajo demanda
Consulta solo las necesarias; declara recursos ausentes.

- [visual-baselines](references/visual-baselines.md): Para aprobación, clasificación y estrategia de baselines/CI.
- [visual-comparison](references/visual-comparison.md): Para comparación de capturas, medidas y tolerancias.
- [deterministic-data](references/deterministic-data.md): Para estabilizar datos y condiciones de prueba.
- [browser-testing](references/browser-testing.md): Para inspección y pruebas renderizadas.
- [responsive-testing](references/responsive-testing.md): Para matriz de tamaños, contenedores y diagnóstico adaptativo.
- [storybook-stories](references/storybook-stories.md): Si se usan stories como superficies reproducibles.
- [operating-rules](references/operating-rules.md): Antes de escribir o ejecutar pruebas con efectos.
- [context-discovery](references/context-discovery.md): Si necesitas ampliar contexto o elegir fuentes.
- [evidence-protocol](references/evidence-protocol.md): Para registrar evidencias y limitaciones.
- [finding-classification](references/finding-classification.md): Para gravedad, confianza, esfuerzo y resolución.
- [skill-routing](references/skill-routing.md): Solo ante ambigüedad de responsabilidades.

## Entregable y cierre
- Objetivo, revisión actual y referencia aprobada, herramienta/versión, entorno, matriz y cobertura real; recuentos ejecutados/omitidos/fallidos/aprobados solo si verificables.
- Hallazgos VR-001, etc.: escenario/configuración, referencia/actual, clasificación, gravedad/confianza, artefactos reales, dimensiones/métrica, pasos/comando, impacto, causa o hipótesis, corrección y aceptación reproducible.
- Separa correcciones de producto, estabilización de pruebas, infraestructura y cambios de baseline; indica aprobaciones, archivos, resultados y pendientes.
- Cierra con pruebas/informe reproducibles, trazabilidad y limitaciones. Una suite verde no acredita UX, accesibilidad ni fidelidad Figma. Documentación de versiones cuando se necesite: https://playwright.dev/docs/test-snapshots, https://storybook.js.org/docs/writing-tests/visual-testing, https://www.chromatic.com/docs/.

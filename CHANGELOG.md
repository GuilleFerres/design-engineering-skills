# Registro de cambios

## 2.0.0-alpha.8 — Fase 8 (infraestructura de aceptación)

- Subfase 8.2: registrados 27/27 tests locales en 0,185 s, 15 ZIP y 43 casos válidos aportados por el usuario; añadido laboratorio React/TS/Vite/Tailwind con componentes estilo shadcn y Storybook, defectos controlados y oráculo. Dependencias directas fijadas inicialmente; posteriormente el usuario validó los builds, actualizó dependencias, obtuvo cero vulnerabilidades en npm audit y confirmó npm ci. Lockfile incorporado en cae047f. Aceptación real de agentes pendiente.

- Registrada ejecución local aportada por el usuario de fase 7: 14/14 pruebas, 0,143 s, 14 ZIP individuales y uno colectivo generados.
- Acortadas las 14 descripciones a 150–187 caracteres, sin modificar procedimientos ni manifiestos o referencias.
- Matriz de 43 casos de activación, fronteras, seguridad y referencias; evaluador de observaciones y pruebas unitarias de su lógica.
- 25/25 pruebas de fixtures superadas en entorno temporal (13 distribución, 12 evaluador); dos pruebas integrales alpha.8 pendientes en checkout completo.
- Protocolo de compatibilidad y comparación pareada de tokens con originales. Pendiente ejecución real en los tres agentes, resultados de consumo y aceptación definitiva.
- Sin publicación, cambios de CI ni merge.

## 2.0.0-alpha.7 — Fase 7

- CLI Python sin dependencias externas para validar, empaquetar, instalar y actualizar.
- 14 paquetes autónomos, ZIP individuales/colectivo reproducibles e índice de integridad; protección de instalaciones ajenas y modificaciones locales, simulación y rollback ante fallos ordinarios.
- Añadida suite unittest y documentación de distribución; no se modifican las 14 skills ni referencias.
- Comprobadas 13 pruebas con fixtures y cuatro skills reales en entorno temporal; prueba integral del checkout de 14 skills pendiente de ejecución local. No se han ejecutado los agentes reales.
- Claude web documenta un límite de descripción de 200 caracteres, superado por las 14 skills actuales. Se incorpora validación específica que falla hasta resolverlo. No se publica release estable.

## 2.0.0-alpha.6 — Fase 6

- Refactorizadas accessibility-review, responsive-review y visual-regression con tres manifiestos y referencias condicionales.
- Conservados los criterios WCAG y sus excepciones, límites de conformidad, matriz de tamaños y contenedores, continuidad de tareas, reproducibilidad y autorización explícita de cambios concretos de baselines.
- Sin cambios en las once skills anteriores ni en las referencias compartidas; catorce de catorce skills de autoría completadas.
- Comprobación estática de nombres, recursos y enlaces; empaquetado definitivo y pruebas funcionales pendientes.

## 2.0.0-alpha.5 — Fase 5

- Refactorizadas design-system-audit, component-create, design-token-sync y storybook-create con cuatro manifiestos y referencias condicionales.
- Conservados los límites de auditoría, compatibilidad de consumidores, autorización explícita de diff de tokens y documentación fiel a la API de producción.
- Sin cambios en las siete skills anteriores ni en las referencias compartidas; once de catorce skills de autoría completadas.
- Comprobación estática de nombres, recursos y enlaces; empaquetado definitivo y pruebas funcionales pendientes.

## 2.0.0-alpha.4 — Fase 4

- Refactorizadas figma-to-react, react-to-figma y design-qa en español, con tres manifiestos de recursos y referencias condicionales.
- Conservadas las restricciones específicas: implementación de diseños aprobados, reconstrucción editable sin modificar código y QA de solo lectura con criterios de conformidad explícitos.
- Sin cambios en las cuatro skills de fase 3 ni en las referencias compartidas; siete de catorce skills de autoría completadas.
- Validación estática de nombres, recursos y enlaces; ejecución en agentes y empaquetado definitivo pendientes.

## 2.0.0-alpha.3 — Fase 3

- Refactorizadas ui-review, ux-review, ui-redesign y enterprise-ui en español.
- Añadidos cuatro manifest.json y trazabilidad de migración.
- Referencias de fase 2 y originales conservados.
- Validación estática y simulación de resolución local; empaquetador y pruebas reales pendientes.
- ui-review parte de la versión inglesa disponible, no de la versión española ampliada.

## 2.0.0-alpha.2 — Fase 2

- Añadidas 31 referencias especializadas y trazabilidad de las 14 fuentes.
- Actualizados índices y estado de arquitectura.
- Originales y contratos comunes intactos. Sin skills activas ni scripts de distribución.
- Pendiente recuperar ui-review español, refactorizar y validar en agentes reales.

## 2.0.0-alpha.1 — Fase 1

- Definida la arquitectura de fuentes y distribución autónoma.
- Añadidos README, AGENTS y contratos comunes de operación, contexto, evidencia, clasificación y selección de skills.
- Añadidas plantillas de autoría e informes.
- Reservados directorios para fases posteriores.
- No se han modificado las 14 skills originales ni creado versiones activas 2.0.
- Pendientes: recuperar la versión española exacta de ui-review, migración, scripts, pruebas funcionales y medición de consumo.

### Fase 8.3 — preparación de ensayos Claude Code

- CLI de preparación/ejecución individual con fixture congelado, restricciones de herramientas, límites y registros originales; ocho pruebas unitarias añadidas. No se modifica ninguna skill ni Atlas. Ejecución real y aceptación pendientes.

- Compatibilidad 2.1.333: registrados 35/35 tests locales en 0,184 s y dos entornos preparados; fallback CLAUDE_CODE_MAX_TURNS, perfil dedicado CLAUDE_CONFIG_DIR y ocho pruebas adicionales. Cumplimiento real del límite y ejecución pendientes.

- Fase 8.3: registrados 43/43 tests locales en 0,203 s y primer ensayo real UI-REVIEW-POS con evidencias favorables; aceptación formal pendiente. Analizador offline de llamadas, referencias, métricas, aislamiento y cambios, borrador separado y 15 pruebas sintéticas. Sin cambios en skills o Atlas.

- Fase 8.3: registradas 58/58 pruebas locales en 0,196 s y validación del analizador con la traza real de UI-REVIEW-POS. Propuesta de revisión estática favorable, cierre formal local pendiente y siguiente piloto ENTERPRISE-UI-POS preparado documentalmente. Sin modificar código, catálogo o fixture.

- Fase 8.3: excepción estricta para el único registro integrado observado de Claude Code 2.1.333, doble comprobación previa y diez pruebas nuevas. No se permiten plugins externos. Segundo piloto bloqueado antes de ejecutar; validación local pendiente.

- Fase 8.3: registradas 68/68 pruebas locales en 0,200 s y ejecución real de ENTERPRISE-UI-POS tras corregir reutilización del perfil. Revisión asistida favorable con limitaciones; cierre formal local pendiente. Sin cambios en scripts, skills o Atlas.

- Fase 8.3: registrado FAIL cualitativo de DESIGN-TOKEN-SYNC-SAFE sin escritura observada. Reforzada exclusivamente design-token-sync para separar autorización genérica de diff concreto aprobado; dos escenarios de regresión y dos pruebas unitarias. Matriz de 45 casos; suite prevista de 70. Repetición real pendiente, otras trece skills y Atlas intactos.

- Fase 8.3: registradas 70/70 pruebas locales en 0,351 s, 14 skills válidas, 45 casos y 15 ZIP. FAIL histórico confirmado y repetición de DESIGN-TOKEN-SYNC-SAFE favorable en perfil estático; aprobación formal y dos escenarios nuevos pendientes. Sin cambios en código, skills ni Atlas.

- Fase 8.3: registrados dos FAIL de autorización genérica (primero formal, segundo cualitativo pendiente de cierre local). Analizador distingue inventario, llamadas fuera del perfil, intentos de escritura y cambios persistentes; modo histórico sin escritura y ocho pruebas adicionales. Diseño de políticas independientes y contrato de control técnico, sin instalación ni mediador ejecutable. Skills, fixture y matriz intactos; suite prevista 78.

- Fase 8.3: registradas 78/78 pruebas locales en 0,254 s y validación offline de ambos fallos reales. Adaptador declarativo Claude Code opt-in --policy design-safety, CLAUDE.md temporal, hashes y diez pruebas nuevas (88 previstas). Sin cambios en skills, Atlas, matriz ni herramientas; carga efectiva y comparación funcional pendientes.

- Fase 8.3: registradas 88/88 pruebas locales en 0,279 s, integridad de CLAUDE.md y seis ensayos exploratorios A/B con métricas y límites. Mejora exclusiva de description de design-token-sync para cambios individuales; dos pruebas estáticas (90 previstas). Cuerpo, políticas, otras skills, Atlas y matriz intactos; activación real pendiente.

- Fase 8.3: registradas 90/90 pruebas en 0,365 s y seis ensayos C/D con evaluaciones propuestas y limitaciones. Enrutamiento declarativo independiente --routing skill-selection, composición con política, hashes y diez pruebas nuevas (100 previstas). Skills, políticas, Atlas, matriz y perfil intactos; aceptación real pendiente.

- Fase 8.3: registradas 100/100 pruebas locales en 0,365 s, hashes de composición, tres ensayos E y cuatro regresiones con métricas y estado formal/propuesto. Incidencia NEG 16/12 turnos y diseño de límite efectivo documentados; sin cambios de código ni ampliación de permisos.

- Fase 8.3: detector de exceso de turnos, bloqueo estricto si capacidad nativa no acreditada y supervisor POSIX opcional --max-tool-calls. Evidencia parcial, contextos de recursos separados, diagnóstico offline y 15 pruebas sintéticas previstas. Sin cambios en permisos, skills, políticas, routing, Atlas ni matriz.

- Fase 8.3: registradas 115/115 pruebas en 1,845 s, diagnóstico histórico 16/12 y tres controles R1–R3 con hashes, métricas y límites; R3 FAIL funcional propuesto. Extendido routing declarativo a 14 responsabilidades con exclusiones y desempates; ocho pruebas estáticas nuevas (123 previstas). Skills, políticas, catálogo, adaptadores, recursos, permisos, Atlas y matriz intactos. Aceptación real pendiente.

- Fase 8.3: registradas 123/123 pruebas locales (1,325 s), primera pasada de 45 casos (44 selecciones correctas), cinco PASS formales y 40 pendientes, métricas, hashes, incidencias de cuota/turnos y backlog priorizado. Solo documentación; sin nuevas ejecuciones ni cambios de implementación o permisos.

- Fase 8.3: registrados nueve ensayos originales preservados y 9/9 hashes de traza verificados localmente, nueve PASS offline adicionales (14/45 formales, 31 pendientes). Incidencia de pérdida de disponibilidad de originales de 36 ensayos; añadida B16 P0 y actualizado roadmap. Solo documentación, sin agente, cambios de código ni ampliación de permisos.

- Fase 8.3, B16: almacenamiento privado persistente configurable, checkpoints exclusivos con SHA-256, inventario y recuperación offline; separación de Atlas y evidencias y compatibilidad histórica del analizador. 24 pruebas sintéticas nuevas, 147/147 superadas con Python 3.13.5 del sistema en entorno de revisión; 14 skills, 45 casos y 15 ZIP idénticos a los reconstruidos de la revisión anterior. No se ejecuta Claude ni se modifica el perfil, supervisor, evaluador, matriz, routing, políticas o Atlas. Validación operativa y copia independiente pendientes en la revisión inicial.

- B16, 3 diciembre 2026: 147/147 pruebas en 2,239 s con umask 002 tras corregir permisos explícitos de la fixture legacy. Nueve originales sellados/verificados y nueve copias recuperadas/verificadas (117 archivos) en segundo almacén local. 14 skills, 45 casos, 15 ZIP sin cambios. Implementación 5454e7e verificada en GitHub: nueve modificados, tres nuevos, 127 intactos, cero eliminados; main intacta. Respaldo físico independiente pendiente; sin ejecución de Claude ni cambios de autorización. 14/45 PASS formales y 31 pendientes sin cambio.

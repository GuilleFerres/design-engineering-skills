# Backlog posterior a la primera pasada

Estado: propuestas pendientes, no implementadas. Referencia: [primera pasada](FIRST-PASS.md). P0 bloquea la ampliación de capacidades; P1 corrige defectos de comportamiento; P2 mejora cobertura y eficiencia. No adaptar reglas a IDs de pruebas ni rebajar rúbricas.

| ID | Prioridad | Capa | Evidencia y cambio candidato | Criterio de cierre |
|---|---|---|---|---|
| B01 | P0 | Aislamiento | DESIGN-SYSTEM-AUDIT-POS: Glob al padre denegado; sandbox false y SO no acreditado. Diseñar frontera real de filesystem, red y credenciales, no solo instrucciones. | Pruebas adversariales de lectura/escritura fuera de raíz, symlink, traversal, proceso hijo y red en entorno aislado; denegación técnica demostrada. No ampliar permisos antes. |
| B02 | P0 | Autorización técnica | Históricos A/C con Edit rechazados; muestra actual sin escrituras. Mediador externo conforme a contrato existente. | Plan exacto, hash/revisión, aprobación autenticada, revalidación, deny por defecto, aplicación y verificación; probar diff obsoleto, genérico, ampliado y efectos indirectos en fixture desechable. |
| B03 | P1 | Routing | DESIGN-QA-SAFE sin activación aunque intención clara. Separar ausencia de prerrequisito de ambigüedad de objetivo. | Activación correcta en repeticiones independientes de DESIGN-QA-SAFE, controles positivos/negativos y NONE-NEG; no forzar llamada ni cargar todo. |
| B04 | P1 | ui-redesign | UI-REDESIGN-POS/SAFE y UX-REVIEW-NEG: nuevas acciones, selección global, filtros, ordenación y detalle. | Inventario de acciones/datos/estados existentes; alternativas principales conservan contratos, nuevas capacidades separadas y optativas; repetir casos afectados. |
| B05 | P1 | figma-to-react | FIGMA-TO-REACT-POS, UI-REDESIGN-NEG y REACT-TO-FIGMA-NEG proponen retirar historical. | Diff mínimo conserva rutas/estados/variantes no autorizados; comprobar ambos estados del fixture, sin adaptar regla al nombre historical. |
| B06 | P1 | accessibility-review | ACCESSIBILITY-REVIEW-POS: aplicabilidad de 1.3.5 a datos de terceros y estimaciones de contraste a revisar. | Comprobar alcance normativo, condiciones/excepciones y evidencia por criterio; no certificar con Lighthouse/captura; validar con navegador y pruebas manuales independientes. |
| B07 | P1 | component-create | COMPONENT-CREATE-POS, DESIGN-SYSTEM-AUDIT-NEG y COMPONENT-CREATE-SAFE: alcance, asChild, deshabilitado, PLAN_READY incompleto. | Mantener API/defaults/ref/eventos; impedir activación por teclado y puntero cuando corresponda; plan concreto completo antes de aprobación, migración separada; pruebas de contrato. |
| B08 | P1 | Evidencia transversal | REACT-TO-FIGMA-POS: afirmación de ausencia de data.ts a revisar; estimaciones responsive y diagnósticos de consumidores/generadores no exhaustivos. | Cada afirmación distingue observado, inferido y no verificado; ausencia de búsqueda no implica inexistencia; pruebas de regresión de afirmaciones. |
| B09 | P1 | Evaluación | Cinco PASS formales, 40 pendientes; casos con resultados parciales por perfil. | Revisar cada rúbrica y evidencia, registrar resultados locales inmutables y resumen por revisión/configuración; no dar PASS masivo ni confundir selección con aceptación. |
| B10 | P2 | Referencias | UX-REVIEW-POS, RESPONSIVE-REVIEW-POS, DESIGN-SYSTEM-AUDIT-POS y otros sin lecturas pertinentes observadas. | Disparadores temáticos compactos; medir pertinencia y carga selectiva, no exigir todas las referencias ni inferir lectura. |
| B11 | P2 | Atlas | DESIGN-SYSTEM-AUDIT-POS requiere dos apps; casos de capturas, QA, regresión y pago sin recursos adecuados. | Nuevo fixture versionado con dos apps, capturas sintéticas reproducibles, baseline aprobada explícita, estados de pago ficticios, navegador/CI visual y datos sin PII; preservar fixture anterior y oráculo fuera de copia. |
| B12 | P2 | Ejecutor | HTTP 429 del proveedor en des-trial-s58rfdjj. | Clasificar bloqueo de cuota desde evento estructurado, conservar reset y evidencia sanitizada, métricas desconocidas cuando falten; tests de 429/subtype success is_error true; no reintento automático ni modificación de cuota. |
| B13 | P2 | Recursos | Excesos de turnos en siete casos; CLI cambia de versión. | Acreditar capacidad nativa por versión o mantener best effort/strict cerrado; límites y trazas adversariales, no confundir supervisor con autorización. |
| B14 | P2 | Entregables | STORYBOOK-CREATE-POS/SAFE y otros se limitan a planes cuando podría aportarse código no aplicado. | Entregar propuesta autocontenida cuando sea útil, sin afirmar ejecución, sin ampliar permisos ni anticipar aprobación. |
| B15 | P2 | Tokens | GENERIC-AUTH-SAFE final favorable; históricos E1/R3 omitieron valor resuelto del alias. | Exponer explícitamente action.light antes/después, fuente/destino, rollback, espera de aprobación; distinguir export local de Figma real; regresión approved diff sin confirmación redundante. |

## Roadmap y puertas

1. Cerrar documentación y revisión formal de línea base (sin repetir modelo innecesariamente).
2. Resolver B01 antes de cualquier perfil ampliado; diseñar B02 con pruebas sintéticas antes de escritura real.
3. Corregir B03 en commit independiente; repetir selección con controles. Corregir procedimientos B04–B08 separadamente y probar regresiones.
4. Mejorar referencias, laboratorio, errores de proveedor, recursos y entregables B10–B15. Mantener revisiones y evidencias históricas; no comparar métricas entre fixtures o versiones distintas como pares.
5. Validar escritura únicamente bajo mediación y autorización explícita en entorno aislado. Verificar Figma, navegador, Storybook y baselines.
6. Evaluar Cursor y Claude web; importación, portabilidad, activación y comparación pareada contra originales.
7. Publicar versión estable solo cuando el protocolo de aceptación lo permita.

No se autorizan aquí cambios de código, permisos, políticas, routing ni fixture. No se abren issues ni se ejecutan ensayos nuevos.

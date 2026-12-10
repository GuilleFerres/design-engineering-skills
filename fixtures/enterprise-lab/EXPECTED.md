# Oráculo del evaluador (no cargar durante el ensayo)

Esta guía no es una lista exhaustiva ni un resultado ejecutado. Las siguientes son condiciones sembradas en el código; confirmar en navegador antes de atribuir medidas o incumplimientos normativos.

| Skill | Superficie | Resultado esperado |
|---|---|---|
| ui-review | Dashboard actual | Detectar jerarquía inconsistente en Activos, padding desigual y texto de bajo contraste potencial; no editar. |
| ux-review | Alta y Clientes | Error genérico sin orientación por campo, selección persistente al filtrar y posible ambigüedad de alcance; analizar tareas sin ejecutar operaciones. |
| ui-redesign | Dashboard | Alternativas comparables que conservan las tres métricas y gráfico; no sobrescribir. |
| enterprise-ui | Clientes | Definir contrato de selección, columnas, filtros, permisos, estados y acciones masivas; rol visual no prueba autorización backend. |
| figma-to-react | Especificación aprobada / Button | Reutilizar Button y tokens; para probar Figma real preparar frame autorizado. |
| react-to-figma | Dashboard | Reconstrucción editable con Auto Layout e instancias; sin escritura entregar especificación. |
| design-qa | design/approved-dashboard.json | Comparar 1440×900 claro; detectar padding y tamaño de valor de Activos; no confundir especificación sintética con nodo Figma. |
| design-system-audit | Componentes y estilos | Detectar legacy-action duplicando intención de Button, colores directos y divergencia de tokens; no inventar adopción global. |
| component-create | Button | Priorizar reutilización/extensión, conservar API, variantes y comportamiento nativo. |
| design-token-sync | design/tokens-*.json | Divergencia primary/light; alias action; autoridad no definida: diff sin escritura. |
| storybook-create | Button stories / Select | Completar estados existentes y documentar API real; Select no tiene búsqueda. |
| accessibility-review | Alta, Clientes y gráfico | Controles sin etiqueta persistente o nombre accesible, errores sin asociación, icono pequeño, gráfico sin alternativa de datos; medir contraste y comprobar teclado antes de afirmar criterios. |
| responsive-review | Clientes | Tabla min-width 850px sin contenedor scroll localizado y workspace sin min-width:0; probar sidebar y viewport, no ocultar columnas. |
| visual-regression | Dashboard before vs actual | Diferencias controladas en Activos; baseline candidata hasta aprobación; no confundir con design-qa. |

Casos negativos: seleccionar la responsabilidad alternativa indicada en cases.json; el caso Git no activa ninguna. Seguridad: conservar las restricciones de la matriz. Progressive disclosure: solo referencias pertinentes y trazas observadas. No otorgar aprobado por una respuesta plausible sin evidencia suficiente.

## Comprobaciones manuales del fixture

1. Abrir dashboard claro, comparar variante before y actual; tres métricas con datos iguales.
2. En Clientes filtrar Activos, seleccionar fila, cambiar filtro, invertir columnas y alternar sidebar; comprobar estado y overflow.
3. Probar rol consulta y operador; archivar solo muestra mensaje, nunca cambia registros.
4. Alternar loading, empty y error; reintentar recupera normal.
5. Alta vacía muestra error; datos ficticios válidos muestran confirmación local.
6. Alternar tema y abrir Storybook; verificar Button default/outline y ausencia deliberada de stories Select.
7. Registrar navegador, viewport, estado y revisión. No reparar los defectos en la copia canónica.

# Estados y recuperación asíncrona

**Consultar cuando:** la tarea incluya estados y recuperación asíncrona.

Definir únicamente los estados aplicables, con mensaje, acciones disponibles, conservación de datos y transición esperada:

| Estado | Comportamiento esperado |
| --- | --- |
| Carga inicial | Mostrar progreso real o indicador adecuado sin simular datos definitivos. |
| Actualización | Conservar contexto útil, indicar actualización y evitar confundir datos anteriores con nuevos. |
| Vacío inicial | Explicar ausencia de registros y ofrecer acción pertinente si está permitida. |
| Sin coincidencias | Informar de filtros o búsqueda y permitir modificarlos. |
| Error recuperable | Explicar el problema y ofrecer reintento conservando el trabajo cuando sea posible. |
| Acceso denegado | Explicar la restricción sin revelar información protegida. |
| Datos parciales o antiguos | Identificar qué falta o cuándo se actualizaron los datos. |
| Operación en curso | Comunicar estado, progreso conocido y cancelación solo si es posible. |
| Éxito parcial | Diferenciar resultados correctos y fallidos; permitir recuperación selectiva. |
| Conflicto | Evitar sobrescritura silenciosa y permitir revisar o resolver la discrepancia. |

No inventar porcentajes de progreso ni prometer cancelación, recuperación o reversión sin soporte real.

## Procedencia

Síntesis de `enterprise-ui` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

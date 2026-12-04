# Formularios y procesos complejos

**Consultar cuando:** la tarea incluya formularios y procesos complejos.

- Elegir formulario único, secciones o asistente por pasos según dependencias, duración y necesidad de revisión.
- Definir campos, requisitos, dependencias, valores iniciales, ayudas y reglas de validación conocidas.
- Diferenciar campos no aplicables, de solo lectura, deshabilitados y restringidos; explicar restricciones cuando sea seguro.
- Definir validación local y del servidor, errores de campo y globales, preservación de valores y recuperación.
- Definir el comportamiento de campos condicionales al ocultarse; no conservar ni descartar datos silenciosamente cuando pueda afectar al resultado.
- Prevenir pérdida de cambios sin guardar; ofrecer borradores solo si existe soporte y persistencia segura.
- Evitar envíos duplicados mediante estado de envío y controles del servidor adecuados al riesgo; no asumir idempotencia existente.
- Definir confirmación final y siguientes acciones; no mostrar éxito antes de la confirmación real.
- Considerar edición concurrente, conflictos y datos modificados desde la apertura del formulario.

## Comprobación complementaria

Comprobar errores asociados a campos y preservación de datos al retroceder, redimensionar o reintentar.

## Procedencia

Síntesis de `enterprise-ui`, `accessibility-review`, `responsive-review`, `ux-review`, `ui-redesign` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

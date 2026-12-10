# Roles, permisos y operaciones sensibles

**Consultar cuando:** la tarea incluya roles, permisos y operaciones sensibles.

- Definir una matriz de acciones por rol, ámbito y estado de entidad cuando el contexto lo requiera.
- Ocultar acciones si revelar su existencia es inapropiado; deshabilitarlas con explicación cuando ayude a comprender una restricción y sea seguro.
- La interfaz no constituye una barrera de seguridad: la autorización y validación deben aplicarse también en el servidor.
- Contemplar cambios de permisos durante una sesión, acceso directo a rutas y respuestas de autorización denegada.
- Evitar mostrar datos restringidos en mensajes, exportaciones, cachés, búsquedas o prototipos.
- Para operaciones irreversibles, explicitar entidad, ámbito y efecto; utilizar confirmación reforzada solo cuando el riesgo lo justifique.
- Proponer trazabilidad de acciones cuando sea necesaria, distinguiendo historial visible para el usuario de registros técnicos de auditoría.
- No afirmar cumplimiento regulatorio ni implementar políticas de seguridad no confirmadas.

## Procedencia

Síntesis de `enterprise-ui` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

# Arquitectura de pantalla y contexto

**Consultar cuando:** la tarea incluya arquitectura de pantalla y contexto.

- Separar navegación, contexto de entidad, acciones, controles de consulta y resultados según su finalidad.
- Mantener visible el ámbito activo (organización, cuenta, grupo, cliente u otra entidad) cuando afecte a las operaciones.
- Diferenciar cambios de ámbito global de filtros locales y explicar su efecto sobre la información y acciones.
- Definir el comportamiento al cambiar de ámbito: selección, filtros, paginación, permisos y peticiones en curso. Evitar mostrar datos del ámbito anterior como si fueran del nuevo.
- Utilizar páginas, paneles laterales, diálogos o contenido expandible según profundidad, necesidad de comparar información, duración de la tarea y riesgo de perder contexto.
- Evitar diálogos anidados y navegación innecesariamente profunda.

## Procedencia

Síntesis de `enterprise-ui` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

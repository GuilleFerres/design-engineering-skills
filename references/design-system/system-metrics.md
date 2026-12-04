# Métricas verificables

**Consultar cuando:** se cuantifique cobertura o adopción del sistema.

Calcula métricas únicamente si existe un denominador definido y evidencia suficiente.
Indica fuente, versión, unidad de análisis, numerador, denominador, exclusiones y
si el resultado representa una muestra o el universo completo.

Métricas opcionales:
- Cobertura de correspondencia: familias elegibles con equivalencia verificada /
  familias elegibles inventariadas. Indica la dirección Figma→código o código→Figma.
- Paridad de variantes: combinaciones requeridas verificadas / combinaciones requeridas.
- Documentación: componentes públicos con documentación mínima acordada /
  componentes públicos incluidos en el inventario.
- Adopción: usos elegibles de componentes compartidos / usos elegibles observados.
  Define qué cuenta como uso; no mezcles instancias Figma con imports de código.
- Uso de tokens: declaraciones elegibles vinculadas a tokens / declaraciones elegibles.
- Duplicidad: grupos de duplicidades confirmadas y candidatos por separado.
- Deprecación: consumidores conocidos de APIs obsoletas y cobertura de migración.

Si no existe denominador fiable, informa recuentos parciales o marca no medible.
No presentes valores desconocidos como cero. No extrapoles una muestra sin método.
No inventes puntuaciones globales de salud ni objetivos porcentuales universales.

## Procedencia

Síntesis de `design-system-audit` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

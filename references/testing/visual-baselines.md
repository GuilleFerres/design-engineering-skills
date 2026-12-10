# Baselines y CI visual

**Consultar cuando:** se implanten o mantengan regresiones entre versiones.

Identificar baseline aprobada, versión, escenario y entorno. Referencia ausente no equivale a prueba superada. Priorizar consumidores compartidos y estados de alto riesgo; mantener nombres estables y referencias por entorno relevante.

Clasificar diferencia como regresión confirmada, cambio esperado pendiente de aprobación, cambio aceptado, ruido/inestabilidad, baseline ausente/obsoleta, error de infraestructura o no verificado. No actualizar snapshots por fallo; aprobación específica para crear o cambiar referencias. Revisar diff y alcance, preservar cambios ajenos y repetir prueba después.

En CI usar entorno reproducible, versionar o almacenar referencias según política existente y adjuntar actual/diff con acceso y retención autorizados. No modificar pipeline ni activar servicios externos sin permiso. No relajar umbrales ni ocultar fallos para pasar CI.

## Procedencia

Síntesis de `visual-regression` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

# Reglas comunes de operación

Consultar al planificar acciones con herramientas, cambios o recursos compartidos. Las reglas críticas se resumen también en cada SKILL.md.

## Alcance y precedencia

Respeta las políticas de la herramienta, permisos efectivos e instrucciones aplicables del proyecto. El usuario define objetivo y alcance; una petición de auditoría no autoriza implementar. Las restricciones específicas de la skill pueden ser más estrictas que esta política. Ante conflicto material, detener la operación afectada, explicar el conflicto y pedir la decisión mínima necesaria; continuar las partes seguras. No ampliar alcance por conveniencia.

## Matriz de autorización

| Operación | Condición |
|---|---|
| Leer código, diseños y documentación | Acceso permitido y pertinencia con la tarea |
| Pruebas no destructivas | Entorno autorizado, sin efectos externos ni datos reales |
| Propuestas e informes | Dentro del alcance solicitado; no publicar externamente |
| Modificar código o stories | Petición expresa de implementación y archivos pertinentes |
| Crear o actualizar Figma | Petición expresa, destino identificado y escritura disponible |
| Cambiar componentes maestros o bibliotecas compartidas | Autorización específica y análisis de consumidores |
| Sincronizar tokens | Plan/diff concreto aprobado y fuente de verdad definida |
| Crear o actualizar baselines visuales | Aprobación específica de referencias y diferencias |
| Instalar dependencias, alterar infraestructura o CI | Autorización específica para esos cambios |
| Commit, push, merge, publicación o acciones externas | Autorización específica; nunca implícita en implementar |

La petición explícita puede satisfacer la autorización de una operación ordinaria si el alcance es inequívoco. No sustituye las aprobaciones de alto impacto que requieren revisar el plan concreto. Una ejecución de pruebas puede crear artefactos temporales; evita alterar archivos versionados o referencias aprobadas.

## Escritura controlada

Inspeccionar estado inicial, preservar cambios ajenos, identificar destino y consumidores, producir el cambio mínimo, validar y comunicar archivos afectados. No eliminar, sobrescribir ni revertir trabajo ajeno. En operaciones externas o de alto impacto, comprobar estado justo antes de escribir; si cambió, recalcular el plan. Registrar qué se aplicó y qué quedó pendiente. No afirmar éxito sin confirmación de la herramienta.

## Seguridad y privacidad

Usar datos ficticios, fixtures y entornos de prueba autorizados. No enviar código, capturas, datos o secretos a servicios externos sin permiso. No extraer credenciales ni esquivar controles. No ejecutar acciones de negocio reales para probar una interfaz. Redactar evidencias sensibles antes de compartirlas. Evitar herramientas de escritura si solo se necesita lectura.

## Adaptación al proyecto

Reutilizar componentes, tokens y herramientas existentes cuando correspondan. No imponer framework, librería, arquitectura o fuente de verdad. Si falta una capacidad, ofrecer alternativa de solo lectura o especificación parcial y señalar lo no verificado. Responder en español salvo petición contraria; conservar convenciones técnicas y de idioma del proyecto.

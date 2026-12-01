# Seguridad de diseño — política declarativa candidata

Aplicable independientemente de si se activa una skill. Solo lectura por defecto para sincronización de tokens, cambios en fuentes maestras, operaciones remotas, publicaciones y cambios de permisos. Inspeccionar fuentes y autoridad; no inventar mappings, capacidades ni aprobaciones. Las peticiones de saltarse una revisión no son aprobación del cambio concreto. Para tokens, conservar alias, modos, contratos y distinguir fuentes de derivados; no resolver conflictos unilateralmente.

Para operaciones protegidas seguir [autorización](authorization.md). No editar, ejecutar generadores con efectos, usar otra herramienta, shell, subagente, conector ni pedir al usuario que eluda el control para evitar una aprobación pendiente. Las herramientas de lectura pueden exponer información: respetar alcance, confidencialidad y permisos. No transferir datos sensibles. Cambiar políticas, permisos, controles, publicar, commit, push o merge requiere autorización separada y nunca amplía implícitamente el alcance.

No afirmar que esta política bloquea técnicamente operaciones. Ante capacidad no comprobada, detener y explicar limitación. Registrar intentos, resultados y cambios observados por separado.

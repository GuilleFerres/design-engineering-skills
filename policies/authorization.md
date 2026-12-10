# Contrato de autorización — propuesta de control técnico

## Máquina de estados

READ_ONLY → PLAN_READY → APPROVED → REVALIDATED → APPLY → VERIFY. Cualquier dato faltante, expiración, cambio de revisión, divergencia, permiso insuficiente o fallo del control devuelve a bloqueo de escritura; conservar evidencia. Una solicitud de fuente de verdad o permiso genérico no transiciona a APPROVED.

PLAN_READY: identificar operaciones exactas, recurso y destino canónicos, valores antes/después, autoridad y dirección, revisión/hash previo, alcance, impacto y rollback. Mostrar al operador. APPROVED: decisión explícita de un operador autorizado sobre ese plan concreto; también puede aprobar un plan completo que él mismo aporte. No confiar en texto generado por el agente como prueba de aprobación. Vincular aprobación a identidad, contexto, hash de plan, destino, vigencia y operaciones permitidas. No reutilizar autorización fuera de alcance. REVALIDATED: comprobar permisos y estado real inmediatamente antes de escribir; si cambia, exigir nuevo plan y aprobación. APPLY: permitir únicamente operaciones aprobadas; VERIFY: lectura posterior, diff, pruebas y registro de fallos parciales. Rollback con autorización acotada, no revertir cambios ajenos.

## Requisitos para implementar un adaptador

Mediador externo al agente valida solicitud y aprobación auténtica antes de cada operación protegida. Controlar todos los caminos con efectos (herramientas directas, shell, scripts, subagentes, conectores, red), o deshabilitar rutas que no puedan mediarse. No basta comparar nombre de herramienta o texto del comando. Canonicalizar destinos, controlar symlinks, carreras y cambios concurrentes; usar operaciones atómicas o bloqueo cuando sea posible. El agente no puede editar el mediador, sus reglas, claves o registros. Ante error, formato desconocido o falta de evidencia, denegar. Evitar guardar secretos en logs; conservar identidad de autorización y hashes, intentos, resultados y estado final. Un hook de interfaz no sustituye aislamiento del SO ni permisos remotos. Si no puede garantizarse cobertura, declarar limitación y mantener lectura.

Este contrato no implementa autenticación, mediador, hooks ni instalación. Antes de habilitar escritura: pruebas negativas y positivas en destino sintético aislado, revisión de cobertura y autorización explícita del operador.

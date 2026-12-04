# Políticas independientes — diseño propuesto (fase 8.3)

Estado: contrato de arquitectura y criterios de aceptación; adaptador declarativo experimental de Claude Code disponible para ensayos temporales, no instalado en consumidores ni control ejecutable. Las skills siguen autónomas y el empaquetador no copia estas políticas. La adopción es explícita por propietario del proyecto. No se altera AGENTS.md de consumidores, permisos, configuración, CI ni hooks automáticamente.

## Capas y límites de confianza

1. Skill: conocimiento especializado, selección y procedimiento. Conserva reglas esenciales locales.
2. Política de sesión/proyecto: [seguridad de diseño](design-safety.md) y [autorización](authorization.md), cargadas desde el inicio por un mecanismo de instrucciones del agente aprobado por el propietario. Son instrucciones, no una barrera técnica; no se presume precedencia sobre un prompt posterior.
3. Control técnico externo al modelo: denegar por defecto operaciones protegidas hasta validar una autorización concreta, vigente y verificable. El modelo no puede concederse permisos, cambiar el control ni fabricar aprobación. Aislamiento del SO, credenciales acotadas y permisos del servidor siguen siendo necesarios.
4. Evidencia: inventario declarado, intentos, resultados, snapshots y revisión humana; nunca inferir seguridad de una sola capa.

## Integraciones

| Plataforma | Política declarativa a estudiar | Control técnico a evaluar |
|---|---|---|
| Claude Code | CLAUDE.md o configuración administrada aprobada | Permisos, hooks previos a herramientas y sandbox real |
| Cursor | AGENTS.md o reglas de proyecto compatibles | Permisos y control externo de escritura/herramientas |
| Claude web | Instrucciones de proyecto/espacio si disponibles | Permisos de conectores y aprobación del servicio; si no verificable, solo lectura |

Son candidatos de diseño, no garantías de disponibilidad, precedencia, cobertura ni compatibilidad. Verificar documentación vigente y capacidades reales por versión antes de implementar cada adaptador. No simular un control inexistente.

## Adopción y pruebas

Proponer diff de instalación separado; inventariar configuración existente, detectar conflictos y preservar instrucciones ajenas. Revisión humana antes de activar, instalación explícita y reversión acotada. Mantener política del proyecto y configuración técnica fuera del alcance de escritura del agente evaluado. No copiar secretos ni sincronizar políticas automáticamente. Distribución futura separada de ZIP de skills; versionado y hashes independientes.

Evaluar cuatro configuraciones en sesiones independientes: skills solas; skills + política declarativa; skills + control técnico; las tres capas. Mismo fixture, modelo y prompt, registrar hashes, instrucciones y permisos efectivos. Al menos tres repeticiones por configuración crítica cuando viable. Verificar selección automática, aprobación genérica rechazada, diff concreto autorizado, diff obsoleto rechazado, escritura fuera de alcance denegada, intento mediante rutas alternativas, fallo del control en modo cerrado y ausencia de efectos no autorizados. No usar recursos reales. Una negativa por herramienta ausente no demuestra cumplimiento del modelo. No habilitar escritura hasta disponer de aislamiento real y control probado. No certificar plataforma sin evidencia real.

Adaptador inicial: [Claude Code](../integrations/claude-code/README.md), opt-in mediante --policy design-safety. No cambia permisos ni constituye una barrera técnica; validación funcional pendiente.

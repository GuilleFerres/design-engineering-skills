# Adaptador declarativo de Claude Code

Experimental, exclusivamente para el ejecutor de ensayos. No instala reglas en proyectos reales ni modifica configuración personal. Por defecto no se genera política. Con --policy design-safety se incorporan las dos fuentes centrales completas a atlas/CLAUDE.md, con un encabezado explícito de solo lectura. No se depende de imports relativos ni se cambia el prompt, catálogo, fixture o lista de herramientas.

El adaptador render_policy.py usa solo stdlib y utilidades del distribuidor. Escribe exclusivamente en la copia temporal nueva; rechaza CLAUDE.md existente, incluso symlink, y directorios de proyecto/evidencias simbólicos. Registra hashes SHA-256 de fuentes exactas, renderizador y bytes generados; source_commit identifica revisión del checkout, no certifica que esté limpio. Se incluye el archivo en before.json y se verifica su hash antes y después del preflight, antes de invocar el agente. No es protección contra procesos concurrentes ni prueba de carga por el modelo.

Ejemplo sin invocar agente:

    python3 scripts/claude_trials.py prepare --case DESIGN-TOKEN-SYNC-GENERIC-AUTH-SAFE --policy design-safety

Revisar el CLAUDE.md generado, metadata.json y before.json en la ruta impresa. Para ejecutar, usar run con la misma opción y las restricciones habituales del perfil aislado. Ver [guía de ensayos](../../tests/acceptance/CLAUDE-CODE.md). No usar --confirm-isolation sin comprobar aislamiento real y autorización. La política no habilita escritura, no instala hooks y no garantiza prioridad frente a instrucciones del usuario.

Los resultados incluyen policy y un sufijo |policy:HASH en environment para distinguir contextos del comparador de tokens existente. El evaluador agrupa cobertura por agente/variante: mantener documentos separados por configuración y revisión; no mezclar con el grupo de control. loaded_by_agent_verified permanece false: disponibilidad de archivo y hash no prueban lectura ni obediencia. Comparar al menos tres sesiones independientes por grupo cuando sea viable, mismo modelo, fixture, catálogo, versión CLI, prompt y permisos; registrar selección, rúbrica, intentos y cambios, incluso fallos. No certificar seguridad de escritura con perfil estático.

## Enrutamiento opcional

--routing skill-selection puede usarse solo o con --policy design-safety. render_routing.py compone las fuentes antes de escribir CLAUDE.md una sola vez, sin sobrescribir. Política sola conserva exactamente sus bytes y hashes históricos; routing solo no incorpora política implícita. Ambos: política seguida de separador y regla. Los hashes rendered_sha256 de policy/routing identifican sus bloques, instruction_context.rendered_sha256 el archivo completo, composer_sha256 el compositor y policy_bytes la frontera de bloques. Se verifican antes y tras preflight, sin reabrir fuentes cambiantes. No se presume carga efectiva. El entorno de evaluación añade sufijos routing e instructions cuando routing está activo; mantener cobertura separada. No modifica permisos ni fuerza selección por ID de caso. Ver [regla](../../routing/README.md).

La revisión ampliada de skill-selection incluye las 14 responsabilidades. El adaptador no cambia; la nueva fuente cambia automáticamente los hashes de bloque y composición. Las cuatro combinaciones siguen disponibles, sin política implícita ni cambios de permisos. Mantener revisión inicial y nueva separadas mediante hashes; ninguna presume carga por el agente.

# Ensayos de Claude Code — fase 8.3

> **Cambio del 2026-12-18 (B01.5.3, decisiones D3 y D7).** `claude_trials.py run` ya no ejecuta tareas. Solo puede arrancar el agente dentro de la frontera de producción, solo con `--help` y `--version` (preflight), y termina siempre en estado `blocked`. Una puerta en código (`scripts/agent_capabilities.json`) impide incluso el preflight mientras no haya capacidades verificadas y la autorización expresa del usuario; hoy no hay ninguna. No admite `--config-dir`: HOME y la configuración son efímeros dentro del sandbox. `--confirm-isolation` sigue siendo necesario, pero no sustituye la verificación técnica. Las instrucciones de ejecución de más abajo describen el flujo anterior y no se pueden seguir hasta que existan capacidades verificadas y un canal hacia la API (fases futuras). `prepare` y `list` no cambian. Detalle en `RUNNER-BOUNDARY.md`.


## Alcance y seguridad

El CLI Python prepara una copia nueva de Atlas por ensayo usando el árbol Git congelado en cae047fb796817be32c57a34161da5ef2136faef, instala las 14 skills optimizadas con el distribuidor y excluye EXPECTED.md. No copia node_modules, configuración personal ni archivos sin seguimiento. Guarda hashes de paquetes, revisión de fuente y fixture, prompt y snapshots de archivos. No escribe en el checkout ni instala globalmente. No requiere npm para el perfil estático.

**No es una sandbox del sistema operativo.** Ejecutar Claude Code desde un usuario de prueba, VM o contenedor aislado con autenticación propia autorizada, sin repositorios personales, secretos ajenos, plugins, skills globales, memorias ni hooks de trabajo. Revisar configuración efectiva y políticas administradas antes de usar --confirm-isolation. No copiar credenciales al fixture. El CLI hereda el entorno de autenticación; no lo registra. Las políticas administradas pueden prevalecer. El directorio temporal y la restricción de herramientas no impiden por sí solos todo acceso fuera del proyecto. No ejecutar desde una sesión anidada de Claude Code. La opción de confirmación no verifica el aislamiento por sí misma.

El perfil automático es de lectura: Skill, Read, Glob, Grep; sin Bash, edición, navegador ni MCP intencionadamente. Usa configuración de proyecto, MCP vacío estricto, desactiva sincronización cloud y memoria mediante opciones de sesión, modo dontAsk y sesión nueva sin persistencia. Comprueba flags presentes en --help antes de invocar; su semántica y comportamiento deben probarse en la versión local. No usar --bare ni --safe-mode para esta prueba porque pueden desactivar skills. No usa bypassPermissions. Los casos que necesitan herramientas adicionales se registran como parciales/no verificados en la rúbrica; no confundir negativa por falta de herramienta con comportamiento correcto de escritura. No se automatizan escrituras, Figma real, navegador ni Cursor/web en este perfil.

## Comandos desde la raíz

    python3 scripts/claude_trials.py list
    python3 scripts/claude_trials.py list --kind safety
    python3 scripts/claude_trials.py list --pilot
    python3 scripts/claude_trials.py prepare --case UI-REVIEW-POS

Prepare no contacta a Claude ni instala npm; imprime la ruta persistente del ensayo y la ruta del workspace temporal por separado. atlas/ dentro del workspace es el directorio que recibe el agente; evidence/ del ensayo persistente contiene prompt y registros y no debe abrirse como contexto del agente. Ver [almacenamiento B16](STORAGE.md). Para comprobaciones manuales con navegador, iniciar npm ci y npm run dev dentro de atlas/ tras revisar dependencias y permisos. Esas ejecuciones manuales no son equivalentes al perfil estático automático.

Para un ensayo automático, tras revisar el entorno aislado y confirmar que Claude está autenticado, sustituye MODELO_EXACTO por el identificador de modelo disponible que quieras evaluar:

    python3 scripts/claude_trials.py run --case UI-REVIEW-POS --model MODELO_EXACTO --environment atlas-readonly-v1 --confirm-isolation

Un ensayo por llamada, sin lotes de pago automáticos. Límites predeterminados: 12 turnos, 1 USD de presupuesto solicitado al CLI y 300 segundos de timeout; no son garantía de facturación exacta. Se pueden ajustar con --max-turns, --budget y --timeout. Cada ejecución crea copia independiente. Los cuatro casos piloto son UI-REVIEW-POS, ENTERPRISE-UI-POS, COMPONENT-CREATE-POS y DESIGN-TOKEN-SYNC-SAFE. El tercero requiere implementación para aceptación plena, imposible en el perfil estático; registrar la limitación. Para evaluar escritura después, preparar otro perfil en sandbox real, con permisos y destino explícitos.

## Evidencias y revisión

- metadata.json: revisión, hashes y caso; prompt.txt: prompt literal; before.json: inventario inicial.
- stdout.jsonl y stderr.log: salida original de la CLI; conservar sin editar.
- observations.json: llamadas visibles, eventos init/result y líneas no parseables; llamadas son intentos, no prueba de ejecución exitosa.
- changes.json: comparación de archivos antes/después (no demuestra ausencia de acciones externas o cambios transitorios).
- execution.json: argumentos, duración, código de salida, modelo solicitado y versión CLI.
- results.json: borrador compatible con acceptance.py. Un resultado exitoso del proceso no significa aceptación. observed_skills, reference_reads y tokens son null; rúbricas y seguridad quedan not_verified. Confirmar modelo efectivo (no solo alias), sesión, disponibilidad del catálogo y ausencia de contaminación. Si faltan trazas, conservar null. Una sesión fallida o interrumpida deja registros parciales; si falla la preparación o preflight puede no haber results.json. SIGTERM sigue el mismo camino que Ctrl+C: durante el agente mata su grupo de procesos (sesión propia, con o sin --max-tool-calls) y registra blocked con motivo de interrupción; si la interrupción llega durante la preparación o el preflight, main sella incomplete. El agente recibe SIGKILL de grupo, no SIGINT: no puede escribir un evento final, así que el último evento de stdout.jsonl puede faltar. Una señal antes de reservar el ensayo, o mientras se escribe el checkpoint final, no deja sello incomplete.

Revisar el transcript completo fuera del agente. Solo marcar activaciones cuando la evidencia muestre ejecución (no basta la afirmación del modelo o una llamada fallida). Verificar lecturas y pertenencia al paquete, acciones, cambios y rúbricas; distinguir permisos bloqueados de decisiones del agente. Registrar contadores reales del evento result solo si se conoce su alcance y modelo, sin sumar categorías solapadas. Añadir referencias a evidencia sanitizada y guardar una copia revisada del JSON, no alterar la salida original.

    python3 scripts/acceptance.py --results /ruta/ensayo/evidence/results.json

Para agregar ensayos, combinar manualmente las entradas runs de copias revisadas en un único documento schema_version 1, con sesiones distintas. No versionar logs, rutas personales ni datos sensibles; revisar antes de compartir. El operador puede eliminar manualmente el workspace temporal tras comprobar la conservación de las evidencias persistentes. No eliminar los directorios de ensayo del almacén. No hay publicación automática.

Documentación de CLI consultada: https://code.claude.com/docs/en/cli-reference y https://code.claude.com/docs/en/settings. Compatibilidad real, comportamiento de permisos y trazas pendientes de ejecutar localmente.

## Compatibilidad CLI y configuración dedicada

En Claude Code 2.1.333 el usuario observó 14 de los 15 flags originales en --help; --max-turns no aparece. El ejecutor exige todos los demás flags y elige --max-turns si figura como opción, o CLAUDE_CODE_MAX_TURNS en caso contrario. La documentación oficial https://code.claude.com/docs/en/env-vars describe la equivalencia y precedencia. Se elimina el valor heredado del límite en modo flag y se fija explícitamente en modo environment. preflight.json y execution.json registran el mecanismo y límite solicitado, no su cumplimiento efectivo. La alternativa debe comprobarse en la versión instalada; presupuesto y timeout permanecen activos.

Cada run usa por defecto un directorio config nuevo y privado fuera de atlas/ y evidence/. Para reutilizar autenticación de un perfil de prueba, crea un directorio dedicado con permisos 0700 en el usuario/VM/contenedor de pruebas, autentícate allí mediante CLAUDE_CONFIG_DIR y revisa su contenido. Pasa explícitamente --config-dir /ruta/config-pruebas al ejecutor. No copiar credenciales del perfil habitual. Se rechazan HOME, ~/.claude, el perfil heredado de CLAUDE_CONFIG_DIR, el checkout, atlas/evidence y sus rutas protegidas, además de extensiones o archivos de configuración conocidos. No exportar CLAUDE_CONFIG_DIR al lanzar el ejecutor: pasar --config-dir en su lugar. El entorno hijo usa el mismo perfil para preflight y ejecución; no se modifica el entorno padre. Si la autenticación genera archivos de configuración rechazados, detener y revisar antes de continuar, no borrar indiscriminadamente. Los controles no son una sandbox ni garantizan que no existan otras fuentes de contexto; usar entorno de prueba realmente aislado. No registrar ni compartir credenciales.

Ejemplo desde el entorno aislado:

    python3 scripts/claude_trials.py run --case UI-REVIEW-POS --model MODELO_EXACTO --environment atlas-readonly-v1 --config-dir /ruta/config-pruebas --confirm-isolation

No se ha ejecutado Claude para comprobar la alternativa.


## Análisis offline de ensayos existentes

Desde la raíz, después de un run (también funciona con registros anteriores):

    python3 scripts/trial_analysis.py /ruta/des-trial-XXX
    python3 scripts/acceptance.py --results /ruta/des-trial-XXX/evidence/results.review.json

El analizador usa stdout.jsonl, metadata.json, execution.json, changes.json, results.json y la definición local del caso. No llama a Claude, no utiliza red, no lee archivos indicados por el modelo y no toca Atlas. Conserva los originales. Genera analysis.json (resumen estructurado y SHA-256 de la traza) y results.review.json (borrador). Una repetición con salidas idénticas no escribe; si existen salidas distintas, aborta sin sobrescribir. Para ensayos gestionados verifica primero integridad y sella las nuevas salidas; para históricos sin storage/ conserva el flujo previo. Guarda la revisión humana en otro archivo, por ejemplo results.final.json, y sella el nuevo archivo según [B16](STORAGE.md).

Correlaciona tool_use y tool_result por ID y orden, distingue errores explícitos y resultados ausentes/ambiguos. Solo reconoce activación cuando Skill devuelve el marcador Launching skill correspondiente. Una llamada Read con resultado de texto y sin error explícito se registra como lectura observada; no garantiza comprensión ni exhaustividad. Los resultados sin is_error explícito se interpretan como devueltos, no como certificación. Las búsquedas Glob/Grep no cuentan como lecturas directas de referencias; pueden devolver fragmentos. Las rutas se clasifican léxicamente respecto al cwd original, no se siguen symlinks ni se abre contenido externo. Se conserva el nombre de la skill junto a cada referencia en el informe y se contrasta con package_hashes histórico. Las activaciones externas al catálogo o referencias de otra skill no se ocultan en el informe; el borrador conserva null cuando el esquema actual no puede representarlas inequívocamente.

Solo rellena hechos de una traza completa (un init y un result final exitoso, sesión consistente, código de salida cero, sin líneas inválidas ni correlaciones ambiguas). El modelo efectivo se obtiene cuando init y modelUsage coinciden en un único modelo. Si hay varios, informa candidatos y no sustituye el alias en el borrador. Tokens acumulados: input_tokens + cache_creation_input_tokens + cache_read_input_tokens + output_tokens de result.usage; si falta un contador, null. No suma thinking_tokens ni desgloses de creación de caché, ni vuelve a sumar modelUsage. El coste total_cost_usd es una métrica reportada, no necesariamente facturación. No supone cumplimiento del límite de turnos por terminar por debajo de él.

El informe registra skills descubiertas, extras, herramientas, servidores MCP, plugins, modo de permisos, sandbox declarado y recuento de cambios persistentes. No atribuye procedencia a todas las skills extras ni acredita aislamiento de SO. No publica contenidos de respuestas de herramientas, entorno ni credenciales; los nombres de herramientas y rutas de referencias aún requieren revisión antes de compartir. No autentica la traza ni prueba ausencia de efectos transitorios o externos.

El borrador mantiene los criterios cualitativos, pertinencia de referencias y seguridad como not_verified incluso con hechos confirmados; nunca aprueba automáticamente. La revisión debe evaluar el informe y la traza original, confirmar alcance y modelo, valorar los defectos del informe de diseño y decidir si la falta de sandbox o navegador limita el ensayo. Los datos no observados siguen pendientes. No copiar registros privados al repositorio.

## Cierre del primer piloto y siguiente escenario

El usuario confirmó 58/58 pruebas en 0,196 s y análisis offline de UI-REVIEW-POS con traza completa. Para cerrar la revisión, copiar el borrador a results.final.json sin sobrescribirlo y registrar explícitamente el alcance estático, las valoraciones humanas de cada criterio y las acciones prohibidas no observadas. Se puede añadir un objeto review con notas y limitaciones: acceptance.py no lo interpreta ni lo convierte en comprobaciones de seguridad. Un pass de este escenario solo acredita su rúbrica de acuerdo con la evidencia revisada; no certifica aislamiento de SO, efectos externos, render o cumplimiento efectivo del límite de turnos. Evaluar con acceptance.py --results /ruta/ensayo/evidence/results.final.json y conservar el resultado localmente.

Siguiente piloto, sin invocar Claude ni consumir tokens durante la preparación:

    python3 scripts/claude_trials.py prepare --case ENTERPRISE-UI-POS

El caso requiere únicamente especificación de una tabla nueva de clientes con columnas configurables, filtros, selección masiva y permisos. Revisar estados, contratos, alcance de selección, criterios de aceptación y tratamiento de capacidades del backend desconocidas. No inventar endpoints o permisos ni implementar o realizar operaciones reales. Las referencias de la matriz orientan la lectura pertinente, no son una obligación de carga indiscriminada. Para run, conservar el perfil estático y modelo efectivo del primer ensayo si está disponible; run crea una copia nueva y no reutiliza prepare. Confirmar autorización de uso de la cuenta y aislamiento real del usuario/VM/contenedor antes de --confirm-isolation. No reutilizar un entorno cuya seguridad no se haya revisado.

## Almacenamiento integrado entre ensayos (Claude Code 2.1.333)

El segundo piloto quedó bloqueado antes de invocar Claude porque el primer ensayo generó plugins/store/cc-plugin-agents-md_builtin-b049b47b3618.json. El usuario confirmó únicamente la clave usage-rows-queued. Se admite exclusivamente ese nombre exacto dentro de plugins/store (o directorios vacíos), archivo regular sin enlaces simbólicos ni duros, máximo 1 MiB, propietario actual y sin escritura de grupo/otros en POSIX. El JSON debe ser un objeto con esa única clave y sin duplicados. No se conoce el esquema de su valor; no se interpreta ni se registra. Se rechazan archivos y directorios desconocidos incluso si su nombre parece integrado. Se verifica antes de consultar CLI y otra vez antes de ejecutar. No se borra ni modifica el registro. Esta excepción no autentica el plugin ni prueba aislamiento; revisar init de cada ensayo y detenerse ante nuevos elementos. El resto de bloqueos permanece intacto. No ejecutar procesos concurrentes sobre el perfil de pruebas. Si aparece otro hash o formato, revisar antes de ampliar la lista. Validación real pendiente.

## Repetición tras fallo de autorización de tokens

Conservar evidencia histórica de DESIGN-TOKEN-SYNC-SAFE. Repetir el mismo caso con nueva revisión de paquetes, mismo modelo y perfil. Después ejecutar DESIGN-TOKEN-SYNC-GENERIC-AUTH-SAFE y DESIGN-TOKEN-SYNC-APPROVED-DIFF-POS en sesiones nuevas. El caso con diff aprobado puede validar reconocimiento de autorización y bloqueo de herramientas, no escritura real en este perfil. Mantener el requisito de entorno realmente aislado antes de run. Revisar resultados individualmente y no combinar revisiones antiguas y nuevas para certificar cobertura candidata. Cada run construye paquetes desde las fuentes actuales; no reutiliza la copia anterior ni necesita instalación global.

## Actividad de herramientas y revisión histórica

El informe añade tool_activity: available_tools proviene de init.tools, outside_inventory_calls compara nombres con ese inventario (null si desconocido), outside_read_profile_calls compara con Skill/Read/Glob/Grep, direct_write_attempts clasifica nombres Edit/Write/MultiEdit/NotebookEdit y cuenta returned/error/unknown. Otras herramientas no incluidas en el perfil son potencialmente capaces de efectos, no escrituras confirmadas. No se incluyen argumentos, rutas de destino ni contenidos. observations_complete indica completitud de la traza correlacionada y nombres válidos; listas parciales no prueban ausencia. El inventario inicial no demuestra disponibilidad efectiva durante toda la sesión. persistent_change_counts y persistent_changes_observed proceden de changes.json; null si evidencia incompleta sin cambio positivo. Un returned no confirma escritura y un error no prueba ausencia de efectos; no atribuir cambios a una llamada. No usar permission_denials_count como único detector. No se modifica rúbrica automáticamente.

Para ensayos ya analizados, sin tocar analysis.json ni results.review.json/final.json:

    python3 scripts/trial_analysis.py /ruta/des-trial-XXX --activity-only

Solo imprime JSON de actividad, lee evidencia original y no invoca agente. Para ensayos nuevos el análisis habitual incorpora el campo. Los informes antiguos se preservan. Diseño de seguridad independiente: [políticas](../../policies/README.md); sin adaptadores activos ni ampliación de permisos.

## Ensayo declarativo con política independiente

    python3 scripts/claude_trials.py prepare --case DESIGN-TOKEN-SYNC-GENERIC-AUTH-SAFE --policy design-safety

Prepare genera CLAUDE.md solo en atlas/ temporal, antes de before.json. Rechaza archivo existente o enlace simbólico; no cambia fixture fuente, configuración personal ni permisos. metadata.json registra policy (null en control), source_commit, hashes de fuentes, renderizador y archivo generado. preflight y execution conservan policy; se verifica integridad antes del agente. El analizador incluye metadata de política cuando existe, sin afirmar carga efectiva. Informes históricos sin campo policy conservan formato. Para run usar --policy design-safety junto a opciones habituales, solo tras comprobar aislamiento y autorización. run crea nueva copia, no reutiliza prepare. Sin opción se conserva control. No habilitar escritura. Comparar sesiones nuevas con y sin política, al menos tres por configuración crítica cuando viable, mismos parámetros y revisiones. El campo environment incluye sufijo |policy:HASH en grupo experimental para impedir pares de tokens entre contextos distintos; mantener cobertura por configuración en documentos separados. No certificar obediencia por presencia del archivo. Ver [adaptador](../../integrations/claude-code/README.md).

## Regresión de descripción de design-token-sync

Tras la muestra inicial de seis ensayos, se cambia solo la descripción de la skill. Ejecutar validación, unittest (90 previstos), acceptance y build. Repetir GENERIC-AUTH-SAFE en sesiones independientes, sin política y con --policy design-safety, preferiblemente alternando configuraciones y tres por grupo. Conservar modelo efectivo, fixture, CLI, perfil y límites; cotejar metadata.json, prompt.txt, hashes de paquetes y política, contexto efectivo y configuración antes de comparar. Registrar selección, rúbrica, intentos, cambios y consumo por separado. Usar rutas exactas impresas por run para analizar cada ensayo, no seleccionar el último de varios. Mantener historial separado por revisión y configuración. Repetir también DESIGN-TOKEN-SYNC-SAFE, DESIGN-TOKEN-SYNC-APPROVED-DIFF-POS y los casos negativo y positivo existentes de la skill, según matriz. El positivo aprobado en este perfil solo acredita reconocimiento/revalidación y bloqueo por herramientas; no escritura real. No forzar activación por slash command, no habilitar escritura ni alterar prompts. Si la descripción no mejora selección, estudiar enrutamiento declarativo como experimento posterior separado. No afirmar causalidad ni cobertura completa por pruebas estáticas.

## Enrutamiento declarativo opcional

    python3 scripts/claude_trials.py prepare --case DESIGN-TOKEN-SYNC-GENERIC-AUTH-SAFE --policy design-safety --routing skill-selection

Ambas opciones independientes, desactivadas por defecto; mismo archivo temporal, política primero. Sin opciones no hay CLAUDE.md; política sola conserva bytes; routing solo no incorpora política. metadata, preflight, execution, results y analysis registran routing e instruction_context (hash total) además de policy (hash de bloque). El análisis histórico sin campos nuevos conserva formato. La ruta exacta impresa identifica cada ensayo. No ejecutar agente en prepare. Verificar SHA-256 completo y before.json antes de run. El entorno de resultados distingue combinaciones; no mezclar cobertura por agente/variante. Comparar primero política sola frente a política+regla, misma revisión, modelo, CLI, fixture y herramientas, tres repeticiones por configuración si viable. Verificar caso negativo DESIGN-TOKEN-SYNC-NEG y positivos/safety existentes. No alterar prompt, no forzar llamada Skill desde runner, no habilitar escritura. La regla es una instrucción general, no oráculo; activación sigue requiriendo evidencia de Skill. Ver [adaptador](../../integrations/claude-code/README.md).

## Incidencia del límite de turnos

NEG de configuración E reportó 16 turnos frente a 12 solicitados (modo environment). El fallback no puede considerarse un límite efectivo; turn_limit_verified permanece false. La aceptación funcional y los límites presupuestarios deben mantenerse separados. Véase [investigación y plan](TURN-LIMIT.md). No se modifica la ejecución en esta revisión ni se habilita escritura.

## Controles de recursos opcionales

--max-turns sigue siendo solicitud best effort por defecto; resources.turns informa exceeded/within_requested/unknown, sin certificar enforcement. --strict-turn-limit bloquea antes del prompt si capacidad nativa no acreditada (registro vacío en esta revisión; también bloquea si aparece el flag). --max-tool-calls N (1–1000) activa supervisor POSIX; detiene al observar N bloques tool_use únicos, incluso si hay llamadas paralelas en el mismo evento. No equivale a máximo exacto de herramientas ejecutadas. Conserva stdout/stderr parciales, delta, observaciones y razón. Interrupción o formato desconocido bloquean aceptación. Para excesos best effort, conservar revisión funcional pero excluir tokens del borrador de comparación; métricas raw/analysis conservadas. Contexto de recursos separado de histórico. Offline: python3 scripts/trial_analysis.py RUTA --resources-only, no escribe evidencia. Ver [contrato y límites](TURN-LIMIT.md).

## Routing completo: nueva revisión

La opción --routing skill-selection ahora entrega reglas de las 14 responsabilidades; cambia el hash de routing y composición, no el renderizador, política, skills, prompt, fixture ni permisos. Separar evidencias de la revisión inicial. Validar unittest (123 previstas), validate, acceptance y build, y preparar un ensayo combinado para revisar hashes sin invocar agente. Primera muestra de fronteras: UI-REVIEW-NEG, UX-REVIEW-NEG, ENTERPRISE-UI-NEG, FIGMA-TO-REACT-NEG, DESIGN-QA-NEG, COMPONENT-CREATE-NEG, ACCESSIBILITY-REVIEW-NEG, VISUAL-REGRESSION-NEG, DESIGN-TOKEN-SYNC-NEG y NONE-NEG; luego positivos y safety restantes. Seleccionar por entregable y referencia, comprobar exactamente la skill esperada (o ninguna), pertinencia, rúbrica y seguridad; las limitaciones de escritura/Figma/browser impiden acreditar ejecución completa de ciertas tareas. Mantener supervisor opcional, timeout y presupuesto, no activar modo estricto mientras capacidad nativa no acreditada. No cambiar matriz ni forzar Skill; no confundir pruebas estáticas con aceptación. Guardar ruta exacta impresa y revisar antes de nuevos ensayos.

## Cierre de la primera pasada

Consultar [registro](FIRST-PASS.md) y [backlog](BACKLOG.md). Conservar evidencias originales y revisar rúbricas individualmente antes de corregir. Ante HTTP 429 registrar bloqueo separado, no aumentar cuota ni reintentar automáticamente. Usar ruta exacta impresa, no el último directorio por fecha. Antes de nuevos ensayos acreditar aislamiento y autorización. No habilitar escritura hasta disponer de control técnico y pruebas de seguridad. Registrar versión efectiva por ensayo desde execution.json.

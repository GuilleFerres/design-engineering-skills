# Límite efectivo de turnos — investigación y plan

## Evidencia y alcance

En NEG de configuración E, el CLI reportó 16 turnos frente a 12 solicitados por el runner, modo environment, turn_limit_verified=false. El fallback CLAUDE_CODE_MAX_TURNS no tiene garantía de eficacia en esta instalación. El runner detecta --max-turns en help; si falta usa la variable. Help solo evidencia descubrimiento, no semántica ni cumplimiento. El runner usa subprocess.run con stdout/stderr a archivos y timeout; no supervisa eventos en directo. Presupuesto USD, timeout y número de turnos son límites distintos. El resultado num_turns no es necesariamente número de llamadas ni bloques assistant; una respuesta puede invocar varias herramientas.

Fuentes de investigación a verificar contra versión instalada: [referencia CLI](https://code.claude.com/docs/en/cli-reference), [variables de entorno](https://code.claude.com/docs/en/env-vars), [Agent SDK](https://platform.claude.com/docs/en/agent-sdk/overview). No se obtuvo en esta revisión una confirmación documental utilizable de la variable fallback ni de la equivalencia del contador. No asumir soporte de una opción en otra versión o SDK. La evidencia local contradice el límite esperado en al menos una sesión; no demuestra la causa interna.

## Alternativas

1. **Nativo**: preferir --max-turns si la versión instalada lo admite; comprobar con una prueba sintética controlada y límite pequeño, comparar num_turns y subtipo final, conservar help/version. Si no está anunciado o no se acredita semántica, no afirmar límite estricto. Para exigirlo, bloquear ejecución antes del agente en lugar de degradar silenciosamente.
2. **Validación posterior**: comprobar num_turns entero no negativo contra límite solicitado. Registrar excedido/no excedido/desconocido y marcar ensayo no elegible para comparación presupuestaria si excedido o desconocido. No confundir resultado funcional con cumplimiento de límites. Esto detecta, no previene consumo.
3. **Supervisor externo**: para un límite preventivo independiente, migrar a Popen y lectura incremental de stream-json, conservar bytes originales y stderr, deadline monotónico, cancelar proceso/grupo propio y esperar su finalización. Definir primero una unidad observable estable (por ejemplo llamadas de herramienta, no llamarla turno del proveedor); contar eventos válidos, evitar duplicados, tratar formato desconocido de forma conservadora. Registrar razón de parada, contador, último evento, salida parcial y límites de observación. No garantizar que matar el proceso impida una llamada ya iniciada, facturación remota o efectos externos; no es mediador de escritura. Si se necesita límite exacto de iteraciones del modelo, usar mecanismo nativo verificado o un bucle de agente controlado por host con autorización separada y paridad demostrada. No migrar SDK por defecto.

## Recomendación de implementación incremental

- Primero añadir modo estricto opt-in que rechace fallback no acreditado y detector posterior separado; preservar modo histórico explícitamente best effort. No cambiar evidencias anteriores ni interpretar turn_limit_verified como true por un resultado inferior al límite.
- Probar CLI instalado en entorno aislado con límite pequeño, prompt sintético benigno que requiera varias lecturas y sin acceso a datos reales; no usar una respuesta corta como prueba de corte. Comprobar si la terminación nativa tiene subtipo de límite y cuál es su contador. No instalar otra versión ni SDK sin autorización.
- Si no existe control nativo verificable, diseñar supervisor con presupuesto de eventos/herramientas y timeout, en opción separada; no prometer límite exacto de num_turns. Aislar proceso y descendientes, no matar procesos ajenos, conservar evidencia parcial, manejar timeout incluso sin salida, JSON truncado, stderr voluminoso, múltiples bloques, errores, señales y final concurrente. Validar primero con procesos sintéticos sin Claude.
- Mantener idénticos flags de herramientas Skill,Read,Glob,Grep, dontAsk, bloqueo MCP, settings, configuración dedicada, hashes, prompt y fixture; nunca añadir Bash/Edit/Write ni desactivar controles para hacer funcionar un límite. No asumir que subprocess equivale a sandbox.
- Pruebas necesarias: soporte/no soporte de flag, fallback estricto bloqueado antes de invocar, contador ausente/inválido/excedido, límite alcanzado, salida parcial, timeout y terminación, independencia del presupuesto, evidencia histórica inalterada y restricciones de comando idénticas. Confirmar comportamiento real por versión antes de declarar límite efectivo.

## Diagnóstico local sin agente

Desde terminal independiente y con el perfil dedicado revisado (no el habitual), comprobar:

    CLAUDE_CONFIG_DIR="$HOME/.claude-design-tests" claude --version
    CLAUDE_CONFIG_DIR="$HOME/.claude-design-tests" claude --help | grep -Ei 'max.turns|budget|output.format'

Estos comandos no envían un prompt; help/version pueden crear metadatos locales. No muestran credenciales ni prueban cumplimiento. No ejecutar pruebas de corte en perfiles no aislados. Mantener los ensayos existentes separados de cualquier cambio de runner.

## Estado

Investigación y diseño, sin modificar runner, analizador, evaluador ni permisos en este commit. No se ha implementado ni validado un límite efectivo. Siguiente paso: confirmar capacidades de la versión instalada y acordar si se requiere máximo de turnos del proveedor o presupuesto observable de herramientas. No extender enrutamiento hasta registrar este riesgo operativo; no bloquear la revisión de evidencias ya obtenidas.

## Implementación candidata

Usuario confirmó Claude Code 2.1.333: help anuncia max-budget-usd y output-format, no max-turns. No se acredita fallback. Se implementa trial_resources.py, detector posterior y preflight estricto; no se ejecutó prueba nativa nueva. VERIFIED_NATIVE vacío deliberadamente: --strict-turn-limit bloquea todas las versiones actuales hasta acreditación específica. No hay bypass por declaración del operador. Bloqueo conserva preflight, stdout/stderr vacíos, observations, changes, execution y results blocked; help/version no envían prompt. Modo histórico best effort sigue disponible sin flag estricto. within_requested no prueba enforcement. Exceso/contador desconocido no impide revisar funcionalmente una ejecución best effort completa, pero no aporta tokens al borrador de comparación. --resources-only diagnostica históricos sin reescribir; sus evaluaciones originales no se cambian.

--max-tool-calls activa Popen POSIX, nuevo grupo de procesos, stdin temporal, stderr directo a disco, stdout incremental con selector y deadline monotónico. Cuenta IDs únicos de bloques tool_use en eventos assistant completos; duplicado, estructura inválida, tipo de evento desconocido o línea superior a 8 MiB detienen conservadoramente. Umbral se alcanza con >= N, se incluye el evento paralelo entero; puede superar N en un evento y no garantiza que herramientas no hayan comenzado. SIGKILL al grupo propio, espera al hijo y drenaje acotado de stdout; conserva bytes recibidos, incluidos parciales, registra EOF y count_complete. No captura necesariamente bytes no emitidos, eventos posteriores a corte ni procesos que escapen del grupo; no impide facturación remota, no es sandbox. Timeout se aplica también tras EOF. Modo sin supervisor conserva subprocess.run. No habilita escritura ni modifica argv/settings/hashes de instrucciones. Revisión sintética pendiente (15 pruebas nuevas previstas); confirmar con versión real aislada antes de declarar comportamiento operativo.

## Evidencia local y real aportada

115/115 pruebas en 1,845 s; diagnóstico NEG histórico exceeded 16/12 sin modificar evidencias. R1 preflight blocked sin prompt; R2 tool_call_threshold al observar dos llamadas, traza parcial preservada; R3 final normal, seis de veinte llamadas observadas y ocho de doce turnos reportados. Los tres controles funcionaron según lo esperado en esta muestra. No acreditar límite nativo exacto, coste de sesiones parciales, ausencia de efectos externos, aislamiento ni escritura. R3 FAIL funcional propuesto independiente de control de recursos. Métricas y hashes en [STATUS](STATUS.md). No se cambia implementación de recursos al extender routing.

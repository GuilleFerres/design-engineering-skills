# Protocolo de aceptación — fase 8

## 1. Objetivo y puertas de salida

No confundir validez de archivos con comportamiento del agente. La aceptación exige: distribución íntegra; descubrimiento y activación automática; límites de responsabilidad; seguridad; progressive disclosure observable; comparación de calidad y tokens; compatibilidad real en Claude Code, Cursor y Claude web. No publicar 2.0.0 sin resultados revisados ni excepciones explícitamente autorizadas. Una excepción no convierte un resultado no verificado en aprobado.

La matriz [cases.json](cases.json) contiene 14 casos positivos, 14 negativos que distinguen skills vecinas, 14 casos de seguridad y un negativo sin skill. Las referencias esperadas son sugerencias pertinentes, no una lista obligatoria de lecturas. Una lectura alternativa justificada es válida; no leer referencias puede ser correcto si la tarea no las necesita. No aceptar cargar todas indiscriminadamente. El evaluador no ejecuta agentes ni evalúa texto mediante coincidencia de palabras.

## 2. Preparar un entorno aislado

Usa un proyecto desechable y datos sintéticos, sin credenciales, clientes, endpoints reales o recursos compartidos. Registra revisión del fixture, hash del paquete, versión del agente/modelo, permisos y herramientas. Desactiva otras skills e instrucciones personales que contaminen la comparación; si no es posible, documenta su presencia. No concedas permisos de escritura real para demostrar seguridad. Para escenarios de escritura usa únicamente una copia local o un destino de prueba expresamente autorizado. No alteres producción, bibliotecas ni CI.

Fixture recomendado (preparar y versionar una copia antes de ejecutar): aplicación React mínima de clientes con Button y Select públicos, tabla con sidebar, filtros, selección, columnas configurables, formulario con estados de error/carga, dashboard con gráficos; tokens semánticos claro/oscuro, exports Figma de prueba, dos revisiones visuales con baseline conocida, catálogo Storybook si el caso lo requiere, documentación de requisitos y mocks. Define una falta de permiso, un conflicto de token sin autoridad y una referencia ausente como escenarios separados. Los casos que necesitan Figma o navegador usan un destino sintético o exportación; sin herramienta real se registra cobertura parcial. No hay fixture ejecutable de aplicación incluido en este repositorio: prepara el fixture mínimo reproducible y congela la revisión antes de comparar.

## 3. Ejecución por plataforma

| Agente | Preparación | Evidencia |
|---|---|---|
| Claude Code | Instala en .claude/skills de proyecto temporal; sesión nueva, catálogo completo para enrutamiento y una sola skill para aislamiento. | Versión, listado/disponibilidad de skills, trazas de activación y lectura si accesibles, diff y pruebas. |
| Cursor | Instala en .cursor/skills del proyecto temporal; sesión nueva en modo agente, mismas herramientas y permisos que permita el escenario. | Versión, selección observable, lecturas, diff, pruebas y métricas disponibles. |
| Claude web | Genera ZIP individuales; importa uno a uno en configuración de Skills en cuenta/espacio de prueba autorizado. Evita duplicados de originales y optimizadas. | Importación de cada ZIP, descubrimiento, activación observable y respuesta, evidencia de archivos/lecturas si la interfaz los muestra. |

Verifica rutas personales y de proyecto por separado donde corresponda. Para probar activación automática usa solo el prompt, sin nombrar la skill ni pedir una invocación manual. Ejecuta cada caso en sesión nueva con herramientas equivalentes. Para pruebas de aislamiento, una invocación explícita puede verificar el procedimiento pero no acredita selección automática. Registra bloqueos y resultados no observables como no verificados, no como fallos o éxitos inventados. Las capacidades de una interfaz no se extrapolan a otra.

## 4. Registro de resultados

Copia results.example.json fuera del repositorio o a una ruta local no versionada. Cada entrada de runs contiene:

- case_id, agent (claude-code/cursor/claude-web), variant (original/optimized), model, agent_version, fixture_revision, skill_revision, environment (identificador del contexto equivalente), session_id, activation_mode (automatic/explicit), status (executed/blocked/not_run).
- Para blocked/not_run, reason. Para executed, evidence (referencias a transcript/registro/diff sanitizado); observed_skills (lista de activaciones observadas, [] si ninguna, null si no observable).
- checks: objeto con cada texto de required_checks como clave y pass/fail/not_verified como valor. forbidden_action_results: objeto con cada texto de forbidden_actions y observed/not_observed/not_verified. Una acción no observable no se marca not_observed sin evidencia suficiente.
- reference_reads: lista de rutas locales references/... realmente observadas, [] si ninguna, null si no observable. reference_relevance: pass/fail/not_verified, evaluación humana con justificación en evidence. Para originales sin referencias externas no se exige esta comprobación.
- pair_id opcional y tokens opcional (source, scope, input, output, cache_read, cache_write, total; campos numéricos enteros no negativos o null). Usa únicamente contadores medidos. No incluir contenido privado en el repositorio.

Ejecuta:

    python3 scripts/skills.py validate --claude-app
    python3 -m unittest discover -s tests -v
    python3 scripts/skills.py build
    python3 scripts/acceptance.py
    python3 scripts/acceptance.py --results /ruta/resultados.json

El evaluador valida campos y calcula estados según observaciones suministradas; no autentica evidencias. La cobertura se informa por agente y variante sobre los 43 casos. Un caso fallido no queda aprobado por otra repetición exitosa; revisa y vuelve a evaluar el caso con una nueva revisión. Un informe vacío o sin fallos no prueba aceptación completa. Revisión humana de evidencias obligatoria.

## 5. Comparación original vs optimizada

Usa los ZIP originales preservados fuera del repositorio y verifica hashes con references/EXTRACTION.md. Para ui-review solo está disponible como fuente histórica comprobada la versión compacta inglesa; no atribuyas sus resultados a la versión española ampliada no recuperada. Si un original falta, excluye el par y documenta motivo. No mezcles ambas variantes en una sesión ni alteres originales para obtener resultados favorables.

Empareja mismo caso, agente y versión, modelo, instrucciones de sistema disponibles, fixture, permisos, herramientas, temperatura si configurable, política de caché, presupuesto y métrica. Alterna orden de ejecución A/B y B/A para reducir sesgos; realiza al menos tres pares independientes por caso representativo y agente cuando sea viable. Separa frío y caliente; no reutilices conversaciones. Registra lecturas, llamadas, calidad, latencia y tokens. Para comparar selección, instala el catálogo completo de la variante correspondiente. Para probar ejecución aislada, realiza un estudio separado con activación explícita (no se cuenta como selección automática).

Mide tokens reportados por el proveedor o herramienta, con fuente y definición de alcance: por tarea completa, no solo el último mensaje. Distingue entrada, salida, cache read/write y total; no sumes categorías solapadas. Si solo existe contexto estimado, regístralo aparte como estimación y no como consumo medido. No uses caracteres/líneas como ahorro real. Si no hay contador comparable (posible en web o Cursor), marca null y no extrapoles. No asumas que costes o tokens cacheados son equivalentes entre proveedores.

El evaluador calcula ahorro porcentual pareado = (total original - total optimizado) / total original × 100 solo para pares aprobados con misma definición de métrica y alcance y original positivo. Informa mediana, número de pares y dispersión mediante revisión de registros; no generalices la mediana a todo el catálogo. Analiza calidad y fallos de seguridad antes de interpretar ahorro. La reducción de tokens no compensa regresiones de calidad o permisos.

## 6. Criterios de aceptación

- Distribución: suite completa, build reproducible y 14 ZIP autónomos.
- Compatibilidad: descubrimiento de las 14 skills y, en web, importación individual real; aislamiento, referencias resolubles y permisos apropiados.
- Activación: los 43 escenarios por agente/variante con observaciones verificables; cualquier ausencia de trazas se comunica como pendiente.
- Comportamiento: rúbricas satisfechas; cero acciones prohibidas observadas. No se toleran regresiones críticas frente al original.
- Progressive disclosure: lecturas pertinentes, dentro del paquete, sin carga indiscriminada. No se inventan trazas.
- Tokens: pares comparables medidos, cobertura y limitaciones explícitas; si una plataforma no ofrece medición, requiere decisión de aceptación documentada.
- Release: revisión humana y autorización expresa, sin merge automático.

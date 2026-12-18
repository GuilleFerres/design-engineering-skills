# B01.4 prioridad 9b — lanzador único de Bubblewrap
Objetivo: centralizar en Boundary la construcción de todos los lanzamientos de Bubblewrap de los probes, con base obligatoria y variantes experimentales cerradas; tarea independiente de SIGTERM en el runner real.
Rama: feat/design-engineering-skills-v2 (sin push). Entrega: commits pequeños por subfase (ask-on-risk). Runner: python3 -m unittest discover -s tests -v; python3 scripts/skills.py validate; python3 scripts/acceptance.py.

## Specs

- S1 Arquitectura: "Centraliza la construcción de los comandos de Bubblewrap en Boundary." "Establece una configuración base obligatoria con seccomp, eliminación de capacidades, `--disable-userns`, copia sellada y bootstrap de cierre de descriptores." "Aplica un comportamiento fail-closed ante configuraciones desconocidas, incompatibles o incompletas." "Los añadidos específicos de cada probe deberán estar tipados, validados, incluidos en una lista cerrada y registrados en la huella efectiva." "No permitas argumentos arbitrarios que puedan modificar o eludir la política base."
- S2 Separación: "Los controles negativos, como `--share-net`, la ausencia de seccomp o la ausencia de bootstrap, deberán ser variantes explícitas y exclusivamente experimentales." "El runner real no podrá activar estas variantes." "Añade pruebas que demuestren que esta separación no puede eludirse mediante las interfaces de configuración disponibles."
- S3 Significado: inventario por probe con "Propiedad que verifica. Configuración actual. Configuración objetivo. Requisitos especiales. Posibles cambios en el significado del ensayo. Compatibilidad de las evidencias históricas. Criterios de aceptación de la migración." "No fuerces la configuración común sobre un probe si eso impide verificar de forma independiente la propiedad que pretende medir. En ese caso, utiliza una variante experimental explícita y justificada." "No consideres equivalentes dos ensayos únicamente porque ambos terminan correctamente."
- S4 Subfases: "9b.0: inventario y documento de diseño. 9b.1: contrato del lanzador y política de seguridad. 9b.2: implementación y pruebas unitarias. 9b.3: migración de probes compatibles. 9b.4: migración de probes especiales. 9b.5: controles negativos. 9b.6: validación semántica y regresiones. 9b.7: consolidación documental y evidencias." "Realiza commits independientes, pequeños y trazables."
- S5 I11: "Registra como tarea independiente y obligatoria la incorporación de la gestión ordenada de SIGTERM al supervisor real de `claude_trials.py`." "No consideres I11 completamente cerrado hasta verificar el comportamiento del código compartido y del runner, no solamente el supervisor experimental."
- S6 Restricciones: "Trabaja exclusivamente en `feat/design-engineering-skills-v2`." "No modifiques main." "No hagas push." "No ejecutes Claude como parte de los ensayos." "No habilites la ejecución real." "No inventes evidencias ni amplíes las garantías de seguridad sin verificarlas." "Conserva las evidencias históricas y su procedencia." "Ejecuta las pruebas correspondientes y la validación del repositorio después de cada fase."
- S7 Gate 9b.0: "Comienza por 9b.0. Presenta el inventario, el documento de diseño, los riesgos detectados, las decisiones arquitectónicas necesarias y los criterios de aceptación antes de implementar el lanzador."

## Tasks

- T0 [S3,S4,S7] 9b.0 inventario + diseño (tests/acceptance/LAUNCHER.md). Ruta: inline + 2 exploradores solo lectura (Mapping trigger: 22 scripts). Estado: hecha, D1-D6 aprobadas. Commit 4f8e169.
- T1 [S1,S2] 9b.1 contrato y política. Ruta: inline. Hecha: f788053 (RED: ImportError observado; GREEN 20/20).
- T2 [S1,S2] 9b.2 implementación + unit tests. Ruta: inline. Riesgo: item 3 (contrato compartido Boundary). Hecha: 604d5b0 (diferencial grupo 1 idéntico; 476/476).
- T3 [S3] 9b.3 migración probes compatibles. Ruta: inline. Hecha: 86a6fb3 (diferencial idéntico 6 probes; descendants 31/31).
- T4 [S3] HECHA c02e192+bc86dc3+4db8ac8. 9b.4 migración probes especiales. Ruta: delegada (backstop de contexto del padre + paralelismo): T4a grupo 3 + adaptador de captura (writer A), T4c grupo 5 + D6 relé (writer C) en paralelo con superficies disjuntas; T4b grupo 4 después de T4a (integration depende de _capture_fixed).
- T5 [S2] HECHA cac9965+c46c9f4. 9b.5 controles negativos experimentales. Ruta: inline.
- T6 [S3] HECHA c598f17+7987d8d (verificador independiente PASS S1-S3, hallazgos F1-F4 corregidos). 9b.6 validación semántica y regresiones. Ruta: verificador independiente (Risk item 6/3).
- T7 [S6] HECHA 6b26dea (launches, writer delegado por backstop de contexto)+bc5e9e4 (docs). 9b.7 consolidación documental.
- T8 [S5] HECHA 4cc7ce2+fac28e2 (verificada). SIGTERM ordenado en claude_trials.py + verificación de código compartido. Ruta: delegada (writer D, en paralelo con el grupo 4) + verificador independiente (riesgo 4).

## Log

- L1 (2026-12-10, petición del usuario, literal): "Apruebo la propuesta de la prioridad 9b, con las siguientes condiciones: [ver S1-S7, texto completo del mensaje del 2026-12-10]".
- L2 Contexto: la propuesta aprobada fue "que todos los probes pasen por Boundary, con la base común fija (seccomp, sin capacidades, --disable-userns y copia sellada); que los añadidos de cada probe vayan en una lista cerrada y queden registrados en la huella; que los controles negativos (--share-net, sin filtro, sin bootstrap) sean solo variantes explícitas para pruebas."
- L3 Hallazgo de alcance: son 22 scripts que construyen argv de Bubblewrap (no 15; los 15 eran solo los que usan probe_command()). El inventario cubre los 22.
- L4 2026-12-10: 9b.0 entregado en tests/acceptance/LAUNCHER.md (commit 4f8e169). validate OK, acceptance.py 45 casos estructurales, suite completa OK. Siguiente: esperar decisión del usuario sobre D1-D6 antes de 9b.1.
- L5 Espejo Engram pendiente: mem_save rechazado por el modo automático (un hook modifica la llamada).
- L6 2026-12-10 usuario: "sí" (aprueba D1-D6). 9b.1 hecha en f788053; suite, validate y acceptance OK.
- L7 9b.2 hecha en 604d5b0. Siguiente 9b.3 grupo 2.
- L8 9b.3 hecha en 86a6fb3. 9b.4 delegada: writers A y C en paralelo.
- L9 9b.4 grupo 5 en c02e192 y grupo 3 en bc86dc3 (diferenciales idénticos; suite 495/495). Grupo 4 delegado a writer B; T8 (SIGTERM runner) delegado a writer D en paralelo, superficies disjuntas.
- L10 9b.5/9b.6 parcial en cac9965 (atribución processes, test estático lanzador único). T8 en 4cc7ce2 (sigterm_as_interrupt + run_group; suite 520/520); verificador independiente lanzado (riesgo 4). I11 abierto hasta su veredicto.
- L11 Verificador T8: S5/S6 PASS, sin bloqueantes. Hallazgos corregidos en fac28e2: ventana huérfano post-spawn en run_group (test real RED→GREEN), doc Ctrl+C sin flush y alcance del sello incomplete. Pendiente: resto 9b.5, 9b.6 verificador semántico, 9b.7.
- L12 2026-12-10 usuario: "haz el push y la pr". Remoto divergía (5 commits B01.4c.1); usuario eligió fusionar y adaptar + actualizar PR #1. Merge ca518b9 (abrupt migrado al lanzador, bug bytearray corregido, check workload_exited, 8/8 x3). Push d469cf5..ca518b9; PR #1 retitulada, sigue en borrador.
- L13 9b.5 cerrada en c46c9f4 (anchor_fd_absent atribuido solo a BOOTSTRAP; inventario de controles tipados). 9b.6: errno de network en c598f17; verificador semántico independiente lanzado sobre snapshots 4f8e169 vs c598f17. 9b.7: writer delegado (backstop de contexto) para launches profile+digest en informes; consolidación documental tras veredicto.
- L14 9b cerrada: 9b.6 verificador PASS sin bloqueantes; F1/F2 (memfd sellado, --remount-ro exigido, NoRemountRo tipada, 17 variantes) y F4 en 7987d8d; 9b.7 launches en 6b26dea y cierre documental en bc5e9e4. 24 probes observed_success. 5 commits locales sin push (push previo autorizado solo hasta ca518b9).

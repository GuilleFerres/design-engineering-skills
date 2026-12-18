# B01.5 — runner real sobre la frontera de producción
Objetivo: lanzar el agente (solo preflight D8) por la frontera de producción, con el ejecutable entregado como copia sellada y verificada. Rama: feat/design-engineering-skills-v2 (sin push). Entrega: commits pequeños (ask-on-risk). Runner: python3 -m unittest discover -s tests -v; python3 scripts/skills.py validate; python3 scripts/acceptance.py. Detalle y criterios: tests/acceptance/RUNNER-BOUNDARY.md (secciones 5, 8, 9).

## Specs

- S1 D4: "Utilizar una copia sellada mediante memfd." "Estudiar y aplicar los sellos F_SEAL_WRITE, F_SEAL_GROW, F_SEAL_SHRINK y F_SEAL_SEAL." "Verificar el SHA-256 de la copia después de aplicar los sellos y antes de ejecutarla." "Comprobar mediante pruebas activas que no es posible modificar, ampliar o reducir la copia sellada." "Incluir controles negativos que demuestren que las pruebas detectan la ausencia de los sellos." "Ante cualquier fallo de sellado, verificación o compatibilidad, bloquear la ejecución. No introducir un fallback automático al descriptor anclado sin sellar." "No optimizar todavía mediante reutilización de copias selladas entre ejecuciones."
- S2 D4 cond. 4 (reformulada 2026-12-18): "el ejecutable es una copia verificada por SHA-256 dentro del sandbox inmediatamente antes de ejecutarse, creada a partir de un objeto sellado y verificado."
- S3 D4: "Documentar el ciclo de vida de los descriptores y evitar fugas de descriptores o memoria." "Establecer límites de tamaño, concurrencia y consumo de recursos." "Analizar por separado la integridad de las dependencias dinámicas y los riesgos residuales procedentes del host."
- S4 Restricciones: "No ejecutes todavía el binario real de Claude." "Mantén deshabilitada la ejecución real de tareas. No modifiques main ni hagas push sin mi autorización." "Si alguna condición no puede garantizarse técnicamente, detén la subfase afectada y presenta las evidencias del bloqueo."

## Tasks

- T1 [S1-S4] B01.5.1 contrato de agent(). Ruta: inline. Hecha: fe48dbc (RED 11 errores, GREEN 14/14).
- T2 [S1-S3] B01.5.2 entrega sellada + manifiesto + derivación de argv. Ruta: inline. Riesgo: item 2 (sandbox) y 3 (contrato compartido del lanzador) → verificador independiente al final. Estado: hecha y verificada (verificador independiente PASS con hallazgos; FIFO, claves duplicadas y schema booleano corregidos; resto como riesgos residuales para B01.5.3). Commits b34ee4f y el de la corrección. Medición previa: 1cf3ca3 (bloqueo) y d00a8ba (opción 1 aprobada).
- T3 [S4] B01.5.3 runner. Ruta: inline. Riesgo: item 2 y 3 (frontera y contrato del runner). Hecha: e942098 (3a: llave, candado, lanzamiento acotado) y el commit de 3b (runner, tests D3, señales). Verificado de forma independiente y revisión nativa aprobada (791ce8c).
- T4 [S3] B01.5.4 registro de capacidades y puerta. Ruta: inline. Riesgo: item 2 (puerta de seguridad). Hecha en el commit de B01.5.4; verificado de forma independiente, hallazgos corregidos; revisión nativa aprobada.
- T5a [S1-S4] B01.5.5 etapa A, validación sintética (sección 5.4). Medición, informe, verificación independiente y correcciones hechos; revisión nativa y punto de control pendientes.
- T5b [S1-S4] B01.5.5 etapa B, preflight real. Comando dedicado implementado (claude_preflight.py); bloqueada su ejecución: requiere tu autorización expresa y la aprobación de la promoción.

## Log

- L1 (2026-12-18, usuario, literal): "Opción 1, con la condición 4 reformulada como propones"
- L2 Medición: la memfd no se puede ejecutar dentro del sandbox (AppArmor, perfil bwrap); --file hace una copia que se verifica dentro. Ver RUNNER-BOUNDARY.md sección 9.
- L(2026-12-18) Usuario: "Elijo que B01.5.5 incluya la solicitud de autorización para el primer preflight real, sin crear una fase independiente." Dos etapas (A sintética, B real) con punto de control obligatorio; "Esta decisión autoriza la planificación del preflight, no su ejecución." "Si el preflight falla, no debilitar las restricciones para conseguir que el binario arranque."

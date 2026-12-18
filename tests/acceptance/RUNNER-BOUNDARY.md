# B01.5 — Runner real sobre la frontera de producción

Estado: B01.5.0 (inventario y diseño) con las decisiones D1–D8 aprobadas por el usuario el 2026-12-18, con condiciones (sección 5.1). No hay código, no se ha ejecutado Claude y la ejecución real de tareas sigue deshabilitada. Un punto queda bloqueado a la espera de tu decisión: la inmutabilidad del ejecutable (D4, sección 5.2).

## 1. Objetivo y alcance

El objetivo tiene dos partes:
- Que `scripts/claude_trials.py` lance el agente y su preflight solo a través de la frontera de producción de `scripts/trial_bwrap_launcher.py`.
- Que una puerta en código, y no solo `--confirm-isolation`, impida la ejecución mientras falte alguna capacidad requerida.

Además, se define el protocolo por el que una capacidad I01–I15 deja `not_verified`.

Esta fase no hace lo siguiente:
- habilitar la ejecución real;
- dar red o credenciales al agente;
- promover ninguna capacidad.

## 2. Estado actual

| Aspecto | Hoy | Evidencia |
|---|---|---|
| Lanzamiento | `run_group` o `supervise` en el host, con cwd `run/atlas` | `claude_trials.py:317-320` |
| Entorno | `dict(os.environ)` más tres variables | `claude_trials.py:209-216` (el test `test_claude_trials.py:73-84` fija la herencia) |
| Preflight | `claude --help` y `--version` en el host | `claude_trials.py:285-288` |
| Puerta de ejecución | Solo la bandera del operador `--confirm-isolation` | `claude_trials.py:411` |
| `execution_allowed` y `boundary_verified` | El runner no los lee | Solo existen en `trial_isolation.py:87-88`, `trial_bwrap_mounts.py:97-98` y `trial_bwrap_backend.py:54-55` |
| Separación de módulos | El runner no puede contener «bwrap» ni cargar módulos de Bubblewrap o del lanzador | `tests/test_trial_bwrap_launcher.py:412-428`; LAUNCHER.md 9 |
| Ejecutable | `~/.local/bin/claude`, un ELF x86-64 dinámico de 300 528 488 bytes bajo HOME, que cambia de versión casi a diario | Observado en este equipo |
| API de producción | Sin ejecutable arbitrario, HOME o config escribible, lista de entorno, cwd ni red | `trial_bwrap_launcher.py`, `production()` |

Lo único que impide hoy una ejecución real es una regla documental: el respaldo físico de B16 y «Resolver B01 antes de cualquier perfil ampliado». No hay nada en código.

## 3. Requisitos ya fijados por los documentos

- **Entorno.** Lista positiva mínima; no copiar `os.environ` (ISOLATION.md, diseño candidato).
- **Ejecutable.** El ejecutable y sus dependencias se resuelven y se verifican antes del lanzamiento.
- **Credenciales.** No montar un perfil autenticado ni credenciales reales en pruebas sintéticas.
- **Transporte del proveedor.** «No habilitar red general para que funcione Claude… Si no puede mediarse de forma compatible con la CLI, mantener bloqueo».
- **Preflight.** No ejecutar `--help` ni `--version` fuera de la frontera (I14). Registrar el resultado por capacidad y no declarar `verified` a partir de una prueba unitaria.
- **Promoción.** Requiere una revisión independiente de cobertura y la evidencia del host. Ninguna fila basta para el perfil real mientras no exista lanzador de Claude.

## 4. Diseño propuesto

1. **Perfil de agente en producción.** Una entrada nueva y cerrada: `launcher.agent(fixture, runtime, info_fd)`. Comparte la base obligatoria de `production()` y añade solo campos tipados y validados:
   - el ejecutable del agente (D4);
   - HOME y la configuración como tmpfs efímeros dentro del sandbox (D5);
   - un entorno por lista positiva fija con `--setenv`;
   - cwd `/atlas`.

   No admite argv libre, no tiene red y su perfil sale en la huella (`launches`).
2. **El runner usa solo esa entrada.** Preflight y lanzamiento principal comparten el mismo Boundary. Se comprueba su digest antes de cada uno, como `trial_bwrap_boundary.launch_main` (I14). El runner sigue sin poder importar `trial_bwrap_experiments`.
3. **Puerta en código.** `run` se niega a lanzar si alguna capacidad requerida por el perfil no está `verified` en un registro de capacidades (D6), o si el digest no coincide. Como hoy no hay ninguna verificada, `run` queda bloqueado por código, con un motivo explícito. `prepare` sigue funcionando.
4. **Validación sin Claude.** Un sustituto sintético del agente se lanza por el mismo camino del runner, con el mismo Boundary y la misma puerta forzada solo en los tests. Debe demostrar:
   - el aislamiento de entorno, HOME, red y descriptores;
   - la terminación ante señales;
   - que la evidencia llega a B16.
5. **Registro de capacidades.** Un archivo versionado, verificado contra el host, que solo se puede poblar con el protocolo de D6. Nunca a partir del texto de ayuda, de una afirmación del operador ni de un test unitario.

## 5. Decisiones para el usuario

| ID | Decisión | Opciones | Recomendación |
|---|---|---|---|
| D1 | Transporte hacia la API del proveedor | (a) mantener el bloqueo en esta fase; (b) diseñar ahora un canal mediado (proxy de destino único con autenticación separada) | (a). El agente sin red no puede llamar al modelo, así que la integración sirve para verificar la frontera, no para ejecutar ensayos. El canal mediado sería una fase propia |
| D2 | Credenciales | (a) ninguna en esta fase, solo config sintética; (b) diseñar ya cómo entra un perfil autenticado | (a). Va unida a D1 |
| D3 | Separación del runner | (a) el runner importa solo el lanzador de producción; los tests pasan a exigir que no cargue `trial_bwrap_experiments` y que solo llame a `production`/`agent`; (b) un proceso intermediario separado, con el runner sin importar nada | (a). Es más simple y el contrato del lanzador ya separa perfiles. Cambia la regla de LAUNCHER.md 9 |
| D4 | Entrega del ejecutable | (a) bind de solo lectura anclado del binario versionado exacto (`/proc/self/fd/N`), con SHA-256 comparado con un manifiesto fijado por versión antes de cada lanzamiento; (b) copia sellada (descartada en B01.5.0 como «imposible por los 300 MB»; corregido en 5.2: es viable); (c) solo una lista de versiones permitidas | (a). Las dependencias dinámicas ya vienen de `/usr`, `/lib` y `/lib64` de la base. Una versión nueva exige actualizar el manifiesto y volver a verificar |
| D5 | Estado escribible del agente | (a) HOME y `CLAUDE_CONFIG_DIR` como tmpfs efímeros dentro del sandbox, con su contenido descartado; (b) un directorio del host montado en escritura | (a). Nada del sandbox se escribe en el host; la evidencia sale solo por stdout y stderr hacia B16 |
| D6 | Protocolo de promoción | Una capacidad pasa a `verified` solo si se cumplen las cinco condiciones de abajo | Aprobar tal cual |
| D7 | Cambio de comportamiento de `run` | Con la puerta en código, `run` deja de poder ejecutarse con `--confirm-isolation` mientras falten capacidades | Aceptar. Coincide con la regla documental vigente |
| D8 | Ejecutar el binario real de Claude dentro de la frontera para el preflight (`--help`/`--version`), sin red, sin modelo y sin credenciales | (a) no: toda la validación con el sustituto sintético; (b) sí, solo `--help`/`--version` dentro del sandbox, para comprobar que el binario arranca bajo la frontera | Decisión tuya: tu restricción decía «No ejecutes Claude como parte de los ensayos». Sin (b) no se puede acreditar que el binario real arranque bajo la frontera |

Condiciones de D6. Una capacidad pasa a `verified` solo si:
1. Una prueba activa la mide a través del mismo Boundary que usa el runner, con el mismo perfil y el mismo digest.
2. Se ejecuta en el host de destino, y se registran kernel, arquitectura, versión de bwrap y versión del agente.
3. Hay un control negativo que falla cuando debe.
4. Un verificador independiente revisa la cobertura.
5. El usuario la aprueba, y la aprobación queda registrada como «Decisión del usuario (fecha)».

Si cambia la versión del agente, de bwrap o del kernel, la capacidad vuelve a `not_verified`.

### 5.1 Decisiones del usuario (2026-12-18)

Registro literal de lo aprobado. Cada fila es una «Decisión del usuario (2026-12-18)». Lo que sigue a «Condiciones» es obligatorio y pasa a los criterios de aceptación (sección 8).

| ID | Decisión aprobada | Condiciones |
|---|---|---|
| D1 | Opción A: mantener el bloqueo total de red | El canal mediado hacia la API del proveedor se diseña en una fase independiente, con ADR, modelo de amenazas y pruebas específicas. No se diseña aquí |
| D2 | Opción A: ninguna credencial | Sin credenciales reales, perfiles autenticados ni configuraciones personales. Solo configuración sintética |
| D3 | Opción A: el runner usa solo el lanzador de producción y los perfiles autorizados | Además de los imports, verificar que no exista ninguna ruta alternativa de ejecución que evite la frontera. Documentar el cambio de la regla 9 de LAUNCHER.md (hecho en LAUNCHER.md, sección 9, nota de 2026-12-18) |
| D4 | Opción A condicionada: descriptor anclado, montaje de solo lectura y SHA-256 contra un manifiesto fijado por versión | Analizar y probar explícitamente la sustitución de ruta y la modificación del contenido desde el host. El anclaje del descriptor no se considera suficiente por sí solo para garantizar la inmutabilidad. Justificar con criterios técnicos y de recursos la exclusión de la copia sellada. **Bloqueado en parte: ver 5.2** |
| D5 | Opción A: HOME y `CLAUDE_CONFIG_DIR` como tmpfs efímeros | Sin escritura persistente del agente en el host. Límites de recursos. Evidencias recogidas por componentes externos de confianza, según B16 |
| D6 | Aprobado con ampliaciones | Se mantienen las cinco condiciones. Además, una capacidad vuelve a `not_verified` ante cambios relevantes en el lanzador, el perfil de aislamiento, el manifiesto, las dependencias de ejecución o las políticas de seguridad. Se documentan el alcance y la independencia del verificador |
| D7 | Aprobado: política fail-closed | `--confirm-isolation` no sustituye la verificación técnica ni permite ejecutar tareas si faltan capacidades requeridas |
| D8 | Opción B con autorización estrictamente limitada | Solo el preflight del binario real con `--help` y `--version` dentro de la frontera de producción. Ver el alcance cerrado en 5.3 |

La ejecución real de tareas sigue deshabilitada. `main` no se toca.

### 5.2 Bloqueo: inmutabilidad del ejecutable (D4)

Medido en este equipo el 2026-12-18: el binario real es `~/.local/share/claude/versions/2.1.352`, de 319 918 768 bytes (unos 305 MiB), propiedad del usuario con modo 755, en ext4 y sin atributo inmutable. La memoria libre es de unos 20 GiB.

Análisis de las dos amenazas pedidas:
- **Sustitución de la ruta** (renombrar o reemplazar el archivo, o cambiar el enlace simbólico `~/.local/bin/claude`). Un descriptor abierto con `O_PATH`/`O_RDONLY` apunta al inodo original, así que una sustitución posterior no lo afecta. Si la ruta se resuelve y se abre antes de comprobar el hash, y el hash se calcula leyendo ese mismo descriptor, esta amenaza queda cubierta.
- **Modificación del contenido en el sitio** (escribir en el mismo inodo). El anclaje no la impide: el archivo es escribible por el mismo usuario que lanza el runner, y cualquier proceso de ese usuario puede modificar los bytes entre el hash y el `exec`, o mientras se ejecuta. El montaje de solo lectura dentro del sandbox no protege frente al host. Sin privilegios no puedo activar `chattr +i` ni cambiar el propietario.

Consecuencia: con la opción A sola, **la inmutabilidad frente al host no se puede garantizar**. Lo que sí se puede garantizar es detectar la sustitución de ruta y rechazar un hash desconocido en el momento del hash. Una modificación en el sitio posterior al hash quedaría sin detectar.

Corrección a lo que dije en B01.5.0: descarté la copia sellada con «imposible por los 300 MB». No es cierto en este equipo. Una copia en `memfd` con `F_SEAL_WRITE`, `F_SEAL_GROW` y `F_SEAL_SHRINK` ocupa unos 305 MiB de memoria por lanzamiento, y leerla y calcular su hash cuesta del orden de un segundo. Es viable, y es la única opción sin privilegios que sí da inmutabilidad: los sellos impiden escribir en ella incluso al usuario. Sus costes son memoria por lanzamiento (más si hay lanzamientos concurrentes), el tiempo de copia y que el sandbox ejecuta una copia y no el archivo en disco, lo que hay que verificar para el cargador dinámico y para `/proc/self/exe`. La exclusión de la copia sellada, por tanto, no se justifica por los recursos de este equipo. Solo se justificaría si el binario se ejecuta mal desde `memfd`, y eso no está probado.

Decisión que necesito de ti, antes de B01.5.2:
- **(i)** Copia sellada en `memfd` (inmutabilidad real; coste de memoria y tiempo). Es mi recomendación y exige medir que el binario arranca desde ella.
- **(ii)** Descriptor anclado más hash, aceptando por escrito que la modificación en el sitio entre el hash y el `exec` no se previene, solo se detecta en el siguiente lanzamiento. Nunca contaría como inmutabilidad para promover una capacidad.
- **(iii)** Una combinación: anclado y verificado cada vez, con la copia sellada solo como protección durante el preflight de D8.

Hasta entonces B01.5.2 no se implementa. B01.5.1 no depende de esta decisión.

### 5.3 Alcance cerrado de D8 (preflight del binario real)

Autorización específica para el preflight, no una excepción genérica a D7. Condiciones, todas exigibles en código y en tests:
- Lista cerrada de argumentos: solo `--help` y `--version`, nada más. Cualquier otro argv se rechaza antes de lanzar.
- Sin red, sin modelo y sin credenciales.
- Sin acceso a configuración personal ni a repositorios: HOME y config son tmpfs efímeros y el cwd es una fixture sintética.
- Sin plugins, hooks ni servidores MCP externos.
- Sin escritura persistente del agente en el host.
- Límites de tiempo y de recursos.
- Evidencia registrada conforme a B16.
- No se ejecutan prompts, skills, tareas reales ni ensayos que requieran un modelo.
- El resultado se interpreta como «el binario arranca bajo la frontera» y nada más. No valida la ejecución real del agente ni promueve ninguna capacidad.

Si alguna condición no se puede garantizar técnicamente, el preflight real no se ejecuta y se informa del bloqueo. El primer preflight real no se lanzará hasta que 5.2 esté resuelto y la frontera esté implementada y probada con el sustituto sintético.

## 6. Subfases (aprobadas el 2026-12-18)

- **B01.5.1** Contrato de `agent()` y tests en rojo: campos, incompatibilidades, rechazo de argv libre y lista cerrada de D8. No depende de 5.2.
- **B01.5.2** Manifiesto y entrega del ejecutable (D4), con un sustituto sintético. **Bloqueada** hasta resolver 5.2.
- **B01.5.3** Runner: preflight y lanzamiento por el mismo Boundary, entorno por lista positiva, tests de señales adaptados y prueba de que no existen rutas alternativas de ejecución (D3).
- **B01.5.4** Registro de capacidades y puerta en código (D6, D7), con invalidación ampliada.
- **B01.5.5** Verificación independiente y documentación. Ninguna capacidad se promueve sin tu decisión. El primer preflight real (D8) requiere además tu confirmación de que 5.2 está resuelto.

## 7. Riesgos

- **Rotura de la separación.** El runner pasaría a cargar el lanzador. Mitigación: tests de import dinámico y de las entradas permitidas.
- **Cambios de versión.** La CLI cambia de versión casi a diario. Mitigación: manifiesto por versión y bloqueo ante cualquier hash desconocido.
- **Falso verde.** El sustituto sintético no prueba el comportamiento del binario real (D8).
- **Seccomp.** El filtro denylist no se ha comparado con el perfil de syscalls del binario real; podría bloquearlo. Solo se sabría con D8 (b).
- **Tests de señales.** Dependen hoy de PATH y del preflight en el host, así que tendrán que adaptarse.
- **Inmutabilidad del ejecutable.** Ver 5.2: el anclaje no impide la escritura en el sitio por el mismo usuario.
- **Rutas alternativas.** D3 exige probar que ningún camino del runner (subprocess, `os.exec*`, `shutil.which`, `PATH`, módulos cargados dinámicamente) lanza el agente fuera de la frontera. Un test de imports no basta.

## 8. Criterios de aceptación (previos a implementar)

Cada criterio lleva el motivo de la decisión que lo exige. Ninguno se da por cumplido hasta observarlo.

1. **D1/D2.** Ningún perfil del agente tiene red, credenciales, HOME real ni configuración personal. Un test lo comprueba sobre la huella `launches`, y otro intenta una conexión y espera fallo.
2. **D3.** Un test estático y otro dinámico demuestran que `claude_trials.py` solo alcanza `production`/`agent`, que no carga `trial_bwrap_experiments`, y que no existe otro camino de ejecución del agente. El cambio de la regla 9 está documentado.
3. **D4.** La sustitución de ruta tiene un test que la reproduce y falla si el hash no coincide con el manifiesto. La modificación en el sitio tiene un test que mide qué se detecta y qué no, sin afirmar más de lo medido. La justificación de la opción elegida en 5.2 consta con medidas. Un hash o versión desconocidos bloquean el lanzamiento.
4. **D5.** HOME y `CLAUDE_CONFIG_DIR` son tmpfs. Un test comprueba que no queda ningún archivo nuevo en el host tras el lanzamiento. Hay límites de tiempo, memoria, procesos y tamaño de salida, y se prueba que se aplican.
5. **D5/B16.** La evidencia llega a B16 por stdout y stderr, recogida por el runner y no por el agente, con hash.
6. **D6.** Una capacidad pasa a `verified` solo con las cinco condiciones. Un cambio en el lanzador, el perfil, el manifiesto, las dependencias de ejecución, las políticas, bwrap, el kernel o el agente la devuelve a `not_verified`; un test por cada causa. El verificador documenta su alcance y su independencia respecto de quien escribió el código.
7. **D7.** `run` con `--confirm-isolation` y capacidades faltantes se niega con un motivo explícito. `prepare` sigue funcionando. Un test fija el comportamiento anterior de `prepare` para no regresar.
8. **D8.** Un test demuestra que cualquier argv distinto de `--help` o `--version` se rechaza antes de lanzar, que el preflight no puede recibir prompt, skill ni tarea, y que no hay red, plugins, hooks ni MCP. La evidencia se registra en B16. El informe dice expresamente que no valida la ejecución real del agente.
9. **Global.** La ejecución real de tareas sigue deshabilitada. Suite completa, `scripts/skills.py validate` y `scripts/acceptance.py` en verde. `main` no se toca.

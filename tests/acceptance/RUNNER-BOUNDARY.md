# B01.5 — Runner real sobre la frontera de producción

Estado: B01.5.0 (inventario y diseño) con las decisiones D1–D8 aprobadas por el usuario el 2026-12-18, con condiciones (sección 5.1). No hay código, no se ha ejecutado Claude y la ejecución real de tareas sigue deshabilitada. D4 se resolvió el 2026-12-18 con la opción (i), copia sellada en `memfd` (sección 5.2); el preflight real de D8 sigue sin ejecutarse.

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
| D4 | **Revisada el 2026-12-18**: opción (i), copia sellada en `memfd`, condicionada a su validación técnica. Sustituye a la opción A del mismo día (descriptor anclado más hash), que se descarta | Ver 5.2: nueve condiciones del usuario y diseño. Se descartan (ii) y (iii) porque no garantizan la inmutabilidad en ejecuciones futuras y podrían separar la frontera verificada de la usada en producción |
| D5 | Opción A: HOME y `CLAUDE_CONFIG_DIR` como tmpfs efímeros | Sin escritura persistente del agente en el host. Límites de recursos. Evidencias recogidas por componentes externos de confianza, según B16 |
| D6 | Aprobado con ampliaciones | Se mantienen las cinco condiciones. Además, una capacidad vuelve a `not_verified` ante cambios relevantes en el lanzador, el perfil de aislamiento, el manifiesto, las dependencias de ejecución o las políticas de seguridad. Se documentan el alcance y la independencia del verificador |
| D7 | Aprobado: política fail-closed | `--confirm-isolation` no sustituye la verificación técnica ni permite ejecutar tareas si faltan capacidades requeridas |
| D8 | Opción B con autorización estrictamente limitada | Solo el preflight del binario real con `--help` y `--version` dentro de la frontera de producción. Ver el alcance cerrado en 5.3 |

La ejecución real de tareas sigue deshabilitada. `main` no se toca.

### 5.2 Inmutabilidad del ejecutable (D4): análisis y decisión

Medido en este equipo el 2026-12-18: el binario real es `~/.local/share/claude/versions/2.1.352`, de 319 918 768 bytes (unos 305 MiB), propiedad del usuario con modo 755, en ext4 y sin atributo inmutable. La memoria libre es de unos 20 GiB.

Análisis de las dos amenazas pedidas:
- **Sustitución de la ruta** (renombrar o reemplazar el archivo, o cambiar el enlace simbólico `~/.local/bin/claude`). Un descriptor abierto con `O_PATH`/`O_RDONLY` apunta al inodo original, así que una sustitución posterior no lo afecta. Si la ruta se resuelve y se abre antes de comprobar el hash, y el hash se calcula leyendo ese mismo descriptor, esta amenaza queda cubierta.
- **Modificación del contenido en el sitio** (escribir en el mismo inodo). El anclaje no la impide: el archivo es escribible por el mismo usuario que lanza el runner, y cualquier proceso de ese usuario puede modificar los bytes entre el hash y el `exec`, o mientras se ejecuta. El montaje de solo lectura dentro del sandbox no protege frente al host. Sin privilegios no puedo activar `chattr +i` ni cambiar el propietario.

Consecuencia: con la opción A sola, **la inmutabilidad frente al host no se puede garantizar**. Lo que sí se puede garantizar es detectar la sustitución de ruta y rechazar un hash desconocido en el momento del hash. Una modificación en el sitio posterior al hash quedaría sin detectar.

Corrección a lo que dije en B01.5.0: descarté la copia sellada con «imposible por los 300 MB». No es cierto en este equipo. Una copia en `memfd` con `F_SEAL_WRITE`, `F_SEAL_GROW` y `F_SEAL_SHRINK` ocupa unos 305 MiB de memoria por lanzamiento, y leerla y calcular su hash cuesta del orden de un segundo. Es viable, y es la única opción sin privilegios que sí da inmutabilidad: los sellos impiden escribir en ella incluso al usuario. Sus costes son memoria por lanzamiento (más si hay lanzamientos concurrentes), el tiempo de copia y que el sandbox ejecuta una copia y no el archivo en disco, lo que hay que verificar para el cargador dinámico y para `/proc/self/exe`. La exclusión de la copia sellada, por tanto, no se justifica por los recursos de este equipo. Solo se justificaría si el binario se ejecuta mal desde `memfd`, y eso no está probado.

Decisión del usuario (2026-12-18): **opción (i)**, copia sellada en `memfd`, condicionada a su validación técnica. Se descartan (ii) y (iii).

#### Condiciones de D4 (del usuario)

1. Copia sellada mediante `memfd`. 2. Estudiar y aplicar `F_SEAL_WRITE`, `F_SEAL_GROW`, `F_SEAL_SHRINK` y `F_SEAL_SEAL`. 3. Verificar el SHA-256 de la copia después de sellar y antes de ejecutarla. 4. **Reformulada por el usuario el 2026-12-18 tras la medición de B01.5.2:** el ejecutable es una copia verificada por SHA-256 dentro del sandbox inmediatamente antes de ejecutarse, creada a partir de un objeto sellado y verificado. (Texto original: «el ejecutable usado es exactamente el objeto sellado y verificado»; no se puede cumplir en este host.) 5. Pruebas activas de que no se puede modificar, ampliar ni reducir la copia. 6. Controles negativos que demuestren que esas pruebas detectan la ausencia de los sellos. 7. Compatibilidad con Bubblewrap y con las restricciones del kernel. 8. Ciclo de vida de los descriptores documentado, sin fugas de descriptores ni de memoria. 9. Límites de tamaño, concurrencia y consumo de recursos. 10. Análisis separado de la integridad de las dependencias dinámicas y de los riesgos residuales del host. 11. Ante cualquier fallo de sellado, verificación o compatibilidad, la ejecución se bloquea, sin fallback automático al descriptor anclado sin sellar. 12. Sin reutilización de copias selladas entre ejecuciones por ahora.

#### Diseño (se valida en B01.5.2; nada de esto está implementado)

- **Entrega (revisada el 2026-12-18 tras la medición de B01.5.2, sección 9).** La `memfd` sellada y verificada la lee Bubblewrap con `--perms 0500 --file FD /agent/claude` hacia un tmpfs del sandbox con tamaño acotado (`--size`), que se remonta de solo lectura (`--remount-ro`). Ese archivo es una copia hecha por Bubblewrap, no el objeto sellado: ejecutar el propio objeto es imposible en este host (AppArmor, sección 9). Por eso se aplica la condición 4 reformulada. No se usa `--ro-bind-data` (el `execve` falla con ENOENT) ni el bind de `/proc/self/fd/N` (Bubblewrap exige una ruta real).
- **Orden fijo.** Resolver y abrir el binario una sola vez; copiar a una `memfd` con `MFD_ALLOW_SEALING`; aplicar los cuatro sellos; leer los sellos de vuelta; calcular el SHA-256 leyendo la propia `memfd`; comparar con el manifiesto por versión y comprobar las dependencias; lanzar Bubblewrap; y, dentro del sandbox y justo antes del `exec`, recalcular el SHA-256 de la copia y compararlo con el esperado. Cualquier fallo bloquea. No existe una rama que lance sin sellos ni sin la comprobación interna.
- **Identidad con lo ejecutado.** Condición 4 reformulada: lo que se ejecuta es una copia verificada por SHA-256 dentro del sandbox inmediatamente antes de ejecutarse, creada a partir de un objeto sellado y verificado. El tmpfs del sandbox es de solo lectura y lo ve solo ese sandbox; un proceso del host no lo modifica sin entrar en sus espacios de nombres. Riesgo residual: un proceso del mismo usuario que entre en el espacio de nombres de usuario del sandbox podría remontarlo en escritura entre la comprobación y el `exec`; es el mismo riesgo que ya asumen la fixture sellada y las demás sondas, y queda fuera del modelo de amenazas de esta fase.
- **Ciclo de vida.** La `memfd` la crea el runner con `MFD_CLOEXEC`, la hereda el hijo solo por `pass_fds` y se cierra en el padre al volver el lanzamiento, tanto en éxito como en error. El sandbox cierra los descriptores superiores a 2 con el bootstrap existente. Los tests comprueban que no quedan `memfd` abiertas ni entradas `/memfd:` visibles tras el lanzamiento, y que la memoria del proceso vuelve a su valor previo.
- **Límites.** Tamaño máximo del binario fijado en el contrato (512 MiB; el actual mide 305 MiB), un solo lanzamiento del agente a la vez, y los límites de tiempo, memoria, procesos y salida de `AgentLimits`. Sin reutilización de copias entre ejecuciones. Memoria: la `memfd` del runner (unos 305 MiB) más la copia en el tmpfs del sandbox (otros 305 MiB), unos 610 MiB por lanzamiento; el tmpfs lleva `--size` igual al tamaño del binario redondeado a página.
- **Evidencia de compatibilidad ya medida (2026-12-18, sin ejecutar Claude).** Kernel 7.0.0-44-generic, Bubblewrap 0.9.0, `vm.memfd_noexec = 0` (se permite ejecutar desde `memfd`). Falta medir la ejecución real desde la `memfd` con un sustituto sintético y, después, la del binario real en el preflight de D8.
- **Dependencias dinámicas.** El binario es un ELF dinámico. Su intérprete y sus bibliotecas vienen de `/usr`, `/lib` y `/lib64` del host, no de la `memfd`. Su integridad es un análisis aparte: el manifiesto por versión incluirá la lista resuelta de dependencias con SHA-256, que se comprueba antes de cada lanzamiento. Esas rutas solo las puede escribir root; un root comprometido queda fuera del modelo.
- **Riesgos residuales del host.** Un proceso con permisos de root o con `ptrace` sobre el runner puede alterar el runner antes de crear la `memfd`; el hash contra el manifiesto detecta un binario distinto, pero no un runner comprometido. La suplantación del manifiesto exige modificar el repositorio. Un kernel que cambie el comportamiento de `memfd` o de los sellos invalida la capacidad (D6).

#### Pruebas exigidas por D4

- Activas: escribir, ampliar y reducir la copia sellada falla, y añadir sellos tras `F_SEAL_SEAL` falla.
- Controles negativos: una copia sin `F_SEAL_WRITE`, otra sin `F_SEAL_GROW`, otra sin `F_SEAL_SHRINK` y otra sin `F_SEAL_SEAL` hacen fallar la comprobación de sellos del lanzador, y cada prueba activa detecta su ausencia.
- Un hash distinto del manifiesto, una versión desconocida y un tamaño mayor que el máximo bloquean el lanzamiento, y ningún camino cae a un descriptor sin sellar.
- Sin fugas de descriptores ni de memoria tras cada lanzamiento, en éxito y en error.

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

Si alguna condición no se puede garantizar técnicamente, el preflight real no se ejecuta y se informa del bloqueo. El primer preflight real no se lanzará hasta que D4 (5.2) esté validado técnicamente, la frontera esté implementada y probada con el sustituto sintético y tú lo confirmes.

## 6. Subfases (aprobadas el 2026-12-18)

- **B01.5.1** Contrato de `agent()` y tests (RED, luego GREEN solo de la validación de la especificación): campos, incompatibilidades, rechazo de argv libre y lista cerrada de D8. Sin derivar argv ni lanzar nada. Autorizada el 2026-12-18.
- **B01.5.2** Manifiesto y entrega del ejecutable por `memfd` sellada (D4, opción (i)), con un sustituto sintético. Si Bubblewrap o el kernel no admiten ejecutar el objeto sellado, se detiene la subfase y se presentan las evidencias.
- **B01.5.3** Runner: preflight y lanzamiento por el mismo Boundary, entorno por lista positiva, tests de señales adaptados y prueba de que no existen rutas alternativas de ejecución (D3).
- **B01.5.4** Registro de capacidades y puerta en código (D6, D7), con invalidación ampliada.
- **B01.5.5** Verificación independiente y documentación. Ninguna capacidad se promueve sin tu decisión. El primer preflight real (D8) requiere que D4 esté validado y la frontera probada con el sustituto sintético, y tu confirmación expresa.

## 7. Riesgos

- **Rotura de la separación.** El runner pasaría a cargar el lanzador. Mitigación: tests de import dinámico y de las entradas permitidas.
- **Cambios de versión.** La CLI cambia de versión casi a diario. Mitigación: manifiesto por versión y bloqueo ante cualquier hash desconocido.
- **Falso verde.** El sustituto sintético no prueba el comportamiento del binario real (D8).
- **Seccomp.** El filtro denylist no se ha comparado con el perfil de syscalls del binario real; podría bloquearlo. Solo se sabría con D8 (b).
- **Tests de señales.** Dependen hoy de PATH y del preflight en el host, así que tendrán que adaptarse.
- **Inmutabilidad del ejecutable.** Cubierta por D4 (i): copia sellada en `memfd`. Queda por validar con Bubblewrap y el kernel (B01.5.2); si falla, se bloquea.
- **Memoria.** Cada lanzamiento ocupa unos 610 MiB (la `memfd` y la copia del sandbox); por eso un solo agente a la vez y sin reutilizar copias.
- **Rutas alternativas.** D3 exige probar que ningún camino del runner (subprocess, `os.exec*`, `shutil.which`, `PATH`, módulos cargados dinámicamente) lanza el agente fuera de la frontera. Un test de imports no basta.

## 8. Criterios de aceptación (previos a implementar)

Cada criterio lleva el motivo de la decisión que lo exige. Ninguno se da por cumplido hasta observarlo.

1. **D1/D2.** Ningún perfil del agente tiene red, credenciales, HOME real ni configuración personal. Un test lo comprueba sobre la huella `launches`, y otro intenta una conexión y espera fallo.
2. **D3.** Un test estático y otro dinámico demuestran que `claude_trials.py` solo alcanza `production`/`agent`, que no carga `trial_bwrap_experiments`, y que no existe otro camino de ejecución del agente. El cambio de la regla 9 está documentado.
3. **D4 (opción (i)).** Se cumplen las doce condiciones de 5.2: sellos `F_SEAL_WRITE`, `F_SEAL_GROW`, `F_SEAL_SHRINK` y `F_SEAL_SEAL` leídos de vuelta; SHA-256 de la propia `memfd` tras sellar y antes de ejecutar; la copia que ejecuta el sandbox se verifica por SHA-256 dentro del sandbox inmediatamente antes del `exec` y procede de la `memfd` sellada y verificada (condición 4 reformulada); pruebas activas de que no se puede escribir, ampliar ni reducir; controles negativos para cada sello ausente; compatibilidad con Bubblewrap y el kernel medida; sin fugas de descriptores ni de memoria; límites de tamaño, concurrencia y recursos; análisis de dependencias dinámicas y riesgos del host documentado; cualquier fallo bloquea sin fallback al descriptor sin sellar; sin reutilización de copias. Un hash o versión desconocidos bloquean el lanzamiento.
4. **D5.** HOME y `CLAUDE_CONFIG_DIR` son tmpfs. Un test comprueba que no queda ningún archivo nuevo en el host tras el lanzamiento. Hay límites de tiempo, memoria, procesos y tamaño de salida, y se prueba que se aplican.
5. **D5/B16.** La evidencia llega a B16 por stdout y stderr, recogida por el runner y no por el agente, con hash.
6. **D6.** Una capacidad pasa a `verified` solo con las cinco condiciones. Un cambio en el lanzador, el perfil, el manifiesto, las dependencias de ejecución, las políticas, bwrap, el kernel o el agente la devuelve a `not_verified`; un test por cada causa. El verificador documenta su alcance y su independencia respecto de quien escribió el código.
7. **D7.** `run` con `--confirm-isolation` y capacidades faltantes se niega con un motivo explícito. `prepare` sigue funcionando. Un test fija el comportamiento anterior de `prepare` para no regresar.
8. **D8.** Un test demuestra que cualquier argv distinto de `--help` o `--version` se rechaza antes de lanzar, que el preflight no puede recibir prompt, skill ni tarea, y que no hay red, plugins, hooks ni MCP. La evidencia se registra en B16. El informe dice expresamente que no valida la ejecución real del agente.
9. **Global.** La ejecución real de tareas sigue deshabilitada. Suite completa, `scripts/skills.py validate` y `scripts/acceptance.py` en verde. `main` no se toca.

## 9. Registro de subfases

- **B01.5.1 (2026-12-18).** Contrato de `launcher.agent()` en `scripts/trial_bwrap_launcher.py`, con 14 tests en `tests/test_trial_bwrap_agent_contract.py` (RED observado: 11 errores por `agent` inexistente; GREEN 14/14; suite completa 571/571).
  - `agent(*, fixture, executable, preflight, info_fd=None, limits=None)` no admite argv libre, entorno, variantes, red, HOME ni cwd (TypeError).
  - `preflight` solo puede ser `help` o `version` (D8), que se traducen a `--help` y `--version`. No existe modo de tarea.
  - `AgentExecutable(fd, sha256, size, version)` valida descriptor, hash de 64 hex, tamaño hasta 512 MiB y versión `N.N.N`. La comprobación de sellos y del hash contra el manifiesto es de B01.5.2.
  - `AgentLimits` fija tiempo, memoria, procesos, salida y tamaño del tmpfs de HOME, con máximos; `MAX_CONCURRENT_AGENTS = 1`. Los aplica el runner en B01.5.3.
  - Entorno fijo por lista positiva (`AGENT_ENV`), fixture en `/atlas` y descriptores distintos.
  - `AgentBoundary` es inmutable y solo se crea con la llave privada del módulo. `require_production` lo rechaza y `require_agent` rechaza lo demás. `args` lanza `NotImplementedError` hasta B01.5.2: no se deriva argv ni se lanza nada.
  - Sin cambios en `production()`, las variantes experimentales ni `claude_trials.py`.

- **B01.5.2, medición previa (2026-12-18). Resultado: BLOQUEADA.** Sin código de producción ni de tests nuevos; guion de medición temporal fuera del repositorio. Se usaron binarios sintéticos del sistema (`/usr/bin/true`, `/usr/bin/python3`), nunca el binario de Claude. Host: kernel 7.0.0-44-generic, Bubblewrap 0.9.0, `vm.memfd_noexec = 0`, `kernel.apparmor_restrict_unprivileged_userns = 1`. La `memfd` se creó con `MFD_ALLOW_SEALING`, se sellaron los cuatro sellos, se leyeron de vuelta y se calculó el SHA-256 desde la propia `memfd` (todo correcto). Después se intentó ejecutarla dentro de la base de producción:

| Intento | Resultado | Cumple D4 |
|---|---|---|
| `--ro-bind /proc/self/fd/N /agent` (monta la propia `memfd`) | `bwrap: Can't find source path /proc/self/fd/3`. Bubblewrap resuelve el origen con una ruta real y una `memfd` no la tiene | No, no arranca |
| `--ro-bind-data N /agent` | `execvp /agent: No such file or directory` (ya documentado en `trial_bwrap_sealed_copy.py`) | No, no arranca |
| `--file N /agent` (con el desplazamiento de la `memfd` en 0) | Arranca: `true` sale con 0 y `python3 --version` imprime «Python 3.12.3» | Parcial: Bubblewrap crea una segunda copia en un tmpfs del sandbox, así que lo ejecutado no es el objeto sellado y verificado (condición 4) |
| Desde dentro del sandbox, `os.execve("/proc/self/fd/N")` sobre la `memfd` heredada | `PermissionError: [Errno 13]`. `os.access(X_OK)` da True, la `memfd` tiene modo 0777 y es del mismo uid. La variante sin seccomp (`NoSeccomp`) da el mismo error, así que no es el filtro | No, no arranca |
| Cargador dinámico: `ld-linux-x86-64.so.2 /proc/self/fd/N` | Código 127, «cannot open shared object file» | No |

Control en el host, fuera del sandbox: `execve("/proc/self/fd/N")` sobre la misma `memfd` sellada funciona (código 0). Control del arnés: la base de producción ejecuta `python("print('hello')")` correctamente.

Causa del cuarto intento, atribuida con el registro del kernel (`journalctl -k`): `apparmor="DENIED" operation="exec" class="file" profile="bwrap" name="/" requested_mask="x" denied_mask="x"`, repetido en cada intento. El perfil `/etc/apparmor.d/bwrap-userns-restrict` del host solo concede `rwlkm` sobre los archivos y limita la ejecución a `pix /**`; una `memfd` no tiene una ruta que case, y AppArmor la identifica como `/`. Es una política del host aplicada a Bubblewrap sin privilegios, no un fallo del lanzador.

Consecuencia: en este equipo **no se puede ejecutar dentro del sandbox el propio objeto `memfd` sellado**, así que no se cumplen la condición 4 («exactamente el objeto sellado y verificado») ni la 7 (compatibilidad con Bubblewrap y el kernel). La condición 11 prohíbe caer a otra vía sin tu decisión. Esta subfase queda detenida y la implementación del manifiesto y de la entrega no ha empezado.

- **Decisión del usuario (2026-12-18): opción 1 tras el bloqueo.** Se acepta ejecutar una copia creada con `--file` y verificada por SHA-256 dentro del sandbox antes del `exec`, con la condición 4 reformulada como consta en 5.2. B01.5.2 se reanuda con ese diseño. Siguen vigentes el resto de condiciones de D4, la prohibición de reutilizar copias y la de caer a una vía sin verificar.

- **B01.5.2 (2026-12-18), implementada con la opción 1.** Código: `scripts/trial_bwrap_agent_delivery.py` y, en `scripts/trial_bwrap_launcher.py`, `AgentBoundary.args`, `pass_fds`, `digest` y `command`. Datos: `scripts/agent_manifest.json`. Tests: 28 en `tests/test_trial_bwrap_agent_delivery.py` (más dos de la corrección del verificador) y uno cambiado en el contrato de 14. RED observado (el módulo no existía). Tras la verificación independiente: ver el último punto de este registro. Diferencial: `production()` y un perfil experimental dan exactamente los mismos argumentos que en HEAD.
  - **Entrega.** `delivered(ruta, versión)` resuelve y abre el binario una vez (sin seguir enlaces tras resolver, solo ficheros regulares, hasta 512 MiB), lo copia a una `memfd`, aplica los cuatro sellos, los lee de vuelta, calcula el SHA-256 de la propia `memfd`, lo compara con el manifiesto (hash, tamaño y dependencias) y solo entonces cede el objeto. Cualquier fallo lanza `DeliveryError` y no hay rama que continúe sin sellos. Un candado impide dos entregas a la vez y la `memfd` se cierra siempre al salir.
  - **Lanzamiento.** Bubblewrap lee la `memfd` con `--file` hacia un tmpfs `/agent` con `--size` igual al binario redondeado a página, remontado de solo lectura. HOME, la configuración y TMPDIR son un tmpfs con `--size` de `AgentLimits.home_bytes`. El proceso previo al agente es un bootstrap de Python que cierra los descriptores superiores a 2, recalcula el SHA-256 de la copia y sale con 97 si no coincide con el digest sellado; solo entonces ejecuta con el entorno fijo.
  - **Pruebas activas y controles negativos.** Escribir, ampliar, reducir y añadir sellos sobre la copia entregada falla. Para cada sello ausente (escritura, ampliación, reducción y `F_SEAL_SEAL`) hay una `memfd` de control que `verify_seals` rechaza y cuya comprobación activa detecta. El lanzador rechaza en `pass_fds` una copia sin los cuatro sellos.
  - **Pruebas del lanzamiento real con un sustituto sintético** (una copia de `python3`): `--version` y `--help` funcionan; un digest falso y una copia manipulada se rechazan dentro del sandbox con código 97; el diseño del sandbox (`/agent` de solo lectura, HOME escribible y efímero, solo la interfaz `lo`, cwd `/atlas`, modo 0500) se comprueba desde dentro; no se crea nada en el host; el desplazamiento de la `memfd` se rebobina en cada lanzamiento; el perfil `agent:preflight` queda registrado en `launches` y `adopt` solo acepta perfiles cerrados.
  - **Ciclo de vida y recursos.** Sin descriptores abiertos tras el uso, ni en error ni cuando falla el cuerpo; `Shmem` sube más de 48 MiB con una copia de 64 MiB y vuelve a menos de 16 MiB al cerrar; sin reutilización entre entregas.
  - **Manifiesto y dependencias dinámicas (análisis aparte).** El manifiesto fija la versión 2.1.352: SHA-256 `8bc94a84…fa2fa`, 319 918 768 bytes y los SHA-256 de seis bibliotecas (`libc`, `libm`, `libdl`, `libpthread`, `librt` y `ld-linux`, resueltas a sus rutas reales bajo `/usr/lib/x86_64-linux-gnu`). Se obtuvieron leyendo el binario como datos y analizando sus cabeceras ELF (`DT_NEEDED` e intérprete, cierre transitivo); no se ejecutó ni `ldd` ni el binario. Cualquier actualización de glibc o de la CLI bloquea el lanzamiento hasta actualizar el manifiesto: es deliberado. Las dependencias se comprueban en el host justo antes del lanzamiento; no se verifican dentro del sandbox, que las ve por `--ro-bind` de `/usr`, `/lib` y `/lib64`.
  - **Riesgos residuales (sin resolver en esta subfase).** (1) Entre la comprobación de dependencias en el host y su carga existe una ventana en la que root podría cambiarlas; un proceso sin privilegios no puede escribirlas. (2) La raíz del sandbox, el `/tmp` de la base de producción y `/home/agent/tmp` no tienen límite de tamaño propio (el verificador midió `/tmp` en unos 20 GB); solo `/home/agent` lleva `--size`. El límite de memoria y de escritura lo tiene que imponer el runner en B01.5.3. (3) Los límites de `AgentLimits` (tiempo, procesos, salida) aún no se aplican. (4) La condición 4 reformulada deja una ventana en el sandbox, descrita en 5.2. (5) La política de AppArmor del host puede cambiar y alterar el comportamiento de `--file`; la capacidad se invalidaría por D6. (6) Esta medición no incluye el binario real de Claude: arrancarlo bajo la frontera es el preflight de D8, todavía no autorizado a ejecutarse.
  - **Verificación independiente de B01.5.2 (2026-12-18).** Un verificador sin acceso de escritura, con sondas reales sobre binarios sintéticos, dio PASS con hallazgos en S1 a S3 y PASS en S4, sin bloqueantes. Los 42 tests de los dos ficheros y la suite completa (599 en ese momento) pasaron. Corregido en esta subfase: un FIFO bloqueaba `delivered()` con el candado tomado (ahora se abre con `O_NONBLOCK` y se rechaza), claves duplicadas en el manifiesto y `schema_version: true` (ahora se rechazan), y la lista de límites del apartado de riesgos. Hallazgos que quedan abiertos y se registran aquí como riesgos residuales:
    - **Procedencia no exigida en la frontera (mayor, para B01.5.3).** `AgentExecutable` es una clase pública y `pass_fds()` solo comprueba los sellos; el digest que se verifica dentro del sandbox es el que aporta quien construye el objeto. El verificador lanzó una `memfd` con contenido arbitrario envuelta a mano y se ejecutó, saltándose manifiesto, dependencias y tamaño. Hoy no es explotable porque `claude_trials.py` no importa ningún módulo de Bubblewrap. B01.5.3 debe cerrarlo con una llave privada, de modo que el runner solo pueda lanzar lo que produjo `delivered()`.
    - **Base de confianza del bootstrap.** El verificador dentro del sandbox es el `/usr/bin/python3` del host y su biblioteca estándar, montados con `--ro-bind /usr`; no están en el manifiesto ni se comprueban. Tampoco están cubiertas las bibliotecas cargadas con `dlopen` ni `ld.so.cache`, solo las seis `DT_NEEDED`.
    - **Concurrencia por proceso.** El candado es un `threading.Lock` local. Dos procesos del runner pueden lanzar a la vez, y entonces la cifra de unos 610 MiB se duplica. Un candado entre procesos queda para B01.5.3.
    - **Descriptor viejo.** El `AgentExecutable` que devuelve `delivered()` sigue existiendo tras cerrar la `memfd`, y su número podría coincidir con otra `memfd` sellada que lo reutilice. Ningún código del repositorio lo hace; el contrato de B01.5.3 lo debe impedir junto con la llave privada.
    - **Entorno del runner hacia `bwrap`.** `bwrap` hereda el entorno del runner (el verificador vio un aviso de `ld.so` por un `LD_PRELOAD` del host). El sandbox usa `--clearenv`, pero B01.5.3 debe sanear el entorno con el que se lanza `bwrap`.
    - **Código de salida 97.** Un agente que saliera con 97 por su cuenta no se distinguiría de un rechazo del bootstrap; el runner no debe interpretarlo como prueba de rechazo.

- **B01.5.3a (2026-12-18), refuerzo de la frontera antes de tocar el runner.** Cierra los hallazgos abiertos del verificador y de la revisión nativa. RED observado (24 de 53 tests fallaban), GREEN 53/53; ficheros `scripts/trial_bwrap_launcher.py`, `scripts/trial_bwrap_agent_delivery.py` y sus tests.
  - **Procedencia.** `AgentExecutable` ya no se puede construir directamente (`PermissionError`): solo lo acuña `delivered()` con una llave privada del módulo del lanzador, y `agent()` rechaza uno cuyo descriptor ya se cerró (`_retire_executable` al salir de `delivered()`). Los tests que necesitan un ejecutable falso usan `_mint_executable`, deliberadamente privada. Sigue siendo una separación de interfaz, no una defensa contra código hostil del propio repositorio.
  - **Candado entre procesos.** `delivered()` toma además un `flock` no bloqueante sobre `des-agent-delivery-<uid>.lock` en el directorio temporal (fichero regular, del usuario, 0600). Un test lo prueba con un segundo proceso real. El descriptor del candado se cierra siempre al salir.
  - **Lanzamiento acotado.** `run_preflight(boundary)` y `run_argv` ejecutan el comando en su propia sesión con un entorno limpio para Bubblewrap (`PATH` y `LANG`, nunca el del runner: un `LD_PRELOAD` del host ya no llega), `cwd=/`, `RLIMIT_AS` igual a `memory_bytes`, sin volcados de memoria, tope de bytes de salida y tiempo máximo, y matan el grupo entero al vencer el tiempo o al desbordar la salida. El resultado lista `limits_enforced` (memoria, salida y tiempo) y `limits_not_enforced`.
  - **Límite de procesos: no garantizado técnicamente.** `AgentLimits.processes` se valida y se registra, pero no se puede imponer: `RLIMIT_NPROC` cuenta los procesos de todo el uid del host (dentro del espacio de nombres de usuario el uid es el mismo), así que un tope bajo mataría los demás procesos del usuario, y un tope por sandbox exige un cgroup que este equipo no concede a un proceso sin privilegios. El resultado lo declara en `limits_not_enforced`. Antes de D8 hay que decidir si basta con el resto de límites, con la salida y el tiempo acotados, o si se necesita `systemd-run --user` con `TasksMax`; no lo he elegido.
  - **Límite de memoria.** `RLIMIT_AS` limita memoria virtual, no residente; un binario que reserve mucho espacio virtual (por ejemplo, un entorno JavaScript) podría fallar con el valor por defecto de 1 GiB sin haber consumido tanto. No se sabe hasta el preflight real de D8; se ajustará entonces con tu aprobación.
  - **Revisión nativa de b34ee4f..775c1bf (2026-12-18).** Aprobada y reconocida (autoridad quemada) con tres revisores (riesgo, resiliencia, fiabilidad) y dos avisos informativos de fiabilidad: tests que dependen del host (`/usr/bin/python3`, AppArmor) y una aserción débil de «sin reutilización». Esta subfase refuerza la segunda (el inodo de la `memfd` cambia entre entregas). La dependencia del host es inherente a las pruebas de la frontera real y queda anotada.

- **B01.5.3b (2026-12-18), runner sobre la frontera.** `scripts/claude_trials.py`: `execute` resuelve el ejecutable con `shutil.which`, deduce la versión del nombre del fichero real (`versions/N.N.N`) y lanza `--help` y `--version` solo con `boundary_preflight`, cada uno con su propia copia sellada, fixture sintética, HOME efímero y sin red. Un `DeliveryError` (versión ausente del manifiesto, hash, dependencias, candado) o un preflight incompleto dejan la ejecución en `blocked` con motivo `Frontera: …`. Si todo va bien, `execute` termina igualmente en `blocked` con `TASKS_DISABLED`: no existe modo de tarea (D1, D2, D7). Se eliminaron del runner `command` y `child_environment` (los constructores del argv y del entorno de un agente en el host) junto con sus tests, y las llamadas a `run_group` y `supervise`, que siguen existiendo en `trial_resources.py` con sus tests pero que el runner ya no puede alcanzar. `config_directory` y `validate_plugin_store` siguen en el runner sin usarse, con sus tests: solo validan una carpeta, no lanzan nada; el runner importa `trial_resources` únicamente para `sigterm_as_interrupt`, `native_verified` y `turn_status`. `--config-dir` se rechaza en `run` (D5).
  - **Tests.** Cuatro tests nuevos en `test_trial_bwrap_launcher.py` (D3: solo las entradas autorizadas, sin rutas alternativas de ejecución, importación transitiva sin el módulo experimental); `test_claude_trials_signals.py` reescrito con un agente sintético real dentro de la frontera: SIGTERM y SIGINT durante el preflight (el grupo entero muere y el ensayo se sella `incomplete`), el control negativo sin manejador (el runner muere sin limpiar y `--die-with-parent` evita que el sandbox siga vivo), el flujo completo bloqueado por código con el recuento dinámico de procesos lanzados (solo `git` y `bwrap`) y la versión ausente del manifiesto (Bubblewrap ni arranca). Dos tests de `test_trial_resources.py` y dos de `test_trial_storage.py` se adaptaron: los caminos «executed» e interrupción en la tarea ya no existen. Suite completa 610/610 en el commit, 614/614 tras la verificación independiente.
  - **Qué se pierde y qué no.** Las pruebas I11 de SIGTERM sobre una tarea real en el host (descendientes que ignoran señales, supervisor de llamadas) ya no se pueden ejecutar porque la tarea no se lanza; su comportamiento sigue cubierto en `test_trial_resources.py` para `run_group` y `supervise`, que quedan sin uso en el runner. Cuando exista un modo de tarea (fase futura, con canal a la API), las pruebas de señales sobre tareas se tendrán que reescribir sobre la frontera.
  - **Pendiente.** B01.5.4 (registro de capacidades y puerta en código) y B01.5.5. El preflight real de D8 sigue sin ejecutarse: la primera ejecución de `run` con el binario real lanzaría `--help` y `--version` de Claude dentro de la frontera, y la autorizaste con condiciones que dependen de B01.5.4 y de tu confirmación expresa.
  - **Guarda de D8 hasta B01.5.4.** Sustituida por la puerta en código de B01.5.4 (entrada siguiente).
  - **Verificación independiente de B01.5.3 (2026-12-18).** Sin acceso de escritura y sin ejecutar Claude: PASS en D7 y D8, y PASS con hallazgos en D3 y D5; no encontró ninguna ruta alternativa de ejecución ni forma de llegar al preflight con la guarda apagada. Corregido: (F1) las pruebas de «sin rutas alternativas» se podían eludir con `posix.system`, `import subprocess as sp`, `from os import execv` o `getattr`; ahora el test fija una lista cerrada de importaciones, rechaza alias y `from`-imports de los módulos que lanzan procesos y los nombres `posix`, `eval`, `exec`, `getattr`…, tiene controles negativos para cada elusión conocida, y la prueba dinámica registra también `os.system`, `os.fork`, `os.exec*`, `os.posix_spawn` y `os.popen`; (F2) borrados `command` y `child_environment`; (F4) el candado entre procesos dependía de `TMPDIR` (dos procesos con `TMPDIR` distinto obtenían entrega a la vez); ahora usa `/run/user/<uid>` o `/tmp`, nunca `TMPDIR`, y un test lo cubre con un segundo proceso con otro `TMPDIR`; (F7) `pass_fds()` y `run_preflight` comprueban ahora que el ejecutable sigue entregado; (F10) el registro de los selectores queda dentro del `try`. Los indicadores `--max-tool-calls` y `--strict-turn-limit` siguen aceptándose pero ahora lo dice su ayuda: solo se registran (F3).
  - **Riesgos residuales añadidos por esa verificación.** (1) `run_argv` es público y acepta cualquier argv; solo el test estático impide que el runner lo llame con otro. (2) `preexec_fn` no es seguro con varios hilos; el runner tiene un solo hilo hoy. (3) Si una excepción (por ejemplo SIGTERM convertido en `KeyboardInterrupt`) llega justo entre `Popen` y el `try`, el grupo no se mata hasta que `--die-with-parent` actúe al morir el runner. (4) Un fichero de candado preexistente con modo 0666 del mismo usuario se acepta sin cambiar su modo (inofensivo, no verificado). (5) `PATH` decide qué `claude` se resuelve; el hash del manifiesto lo ancla a un binario concreto. (6) No hay test de `KeyboardInterrupt` dentro de `run_argv` al desbordarse la salida.
  - **Dos puntos que necesitan tu decisión antes de D8.** (a) `RLIMIT_AS` de 1 GiB probablemente impide arrancar el binario real: el verificador comprobó que otro binario grande (Node) se cae con `ulimit -v 1048576`; no se ejecutó Claude. El tope máximo permitido es 2 GiB. Subirlo, usar otro límite o medirlo en el preflight es una decisión tuya. (b) El límite de procesos no se puede imponer (confirmado: `RLIMIT_NPROC` cuenta todos los procesos del uid y hace fallar `bwrap`); la condición «límites de tiempo y recursos» de D8 queda cumplida en tiempo, memoria virtual, salida y tamaño de los tmpfs, no en procesos. Un fork bomb solo lo acota el tiempo.
  - **Decisiones del usuario (2026-12-18) tras la verificación de B01.5.3.** (1) Memoria: el valor por defecto de `RLIMIT_AS` pasa de 1 GiB a 2 GiB (el máximo del contrato); no garantiza que el binario real arranque, se verá en el preflight de D8. (2) Procesos: se acepta sin límite impuesto; queda documentado como no garantizado y solo lo acotan el tiempo máximo y la muerte del grupo.
  - **Revisión nativa de `775c1bf..ff19e3e` (riesgo alto, escalada por el ítem 2).** Consentimiento concedido por el usuario; tres lentes (riesgo, resiliencia, fiabilidad); aprobada y reconocida, sin bloqueos. Tres avisos informativos: el candado cae a `/tmp` si `/run/user/<uid>` no es privado (solo denegación de servicio), `run_argv` es público y solo lo contiene el test estático, y un decorador de omisión en `test_trial_storage.py`.

- **B01.5.4 (2026-12-18), registro de capacidades y puerta en código (D6, D7).** `scripts/agent_capabilities.json` (versionado; las nueve capacidades en `not_verified`, sin autorización del preflight) y `scripts/trial_capabilities.py`, que solo lo lee: no lo escribe, no lanza procesos y no deriva ningún estado del texto de ayuda, de `--confirm-isolation` ni de un test. Una entrada `verified` exige las evidencias de D6 (perfil, huella, control negativo, verificador independiente, «Decisión del usuario (fecha)»); el registro con claves duplicadas, campos de más o de menos, capacidades desconocidas, estados no válidos o aprobación informal se rechaza y la puerta se cierra. Cada medición queda ligada a una huella con un componente por causa: los ocho módulos del lanzador (perfil y políticas, incluida la de seccomp), el manifiesto, kernel, arquitectura, hash del binario de bwrap (se lee, no se ejecuta) y versión del agente; si cambia cualquiera, la capacidad vuelve a `not_verified` con el nombre del componente. `claude_trials.preflight_gate` es la única llamada de `execute`: el preflight exige siete capacidades verificadas para esa huella más la autorización expresa de D8; una tarea exigiría además `provider_channel` y `credential_free_auth` (D1, D2) y `run` sigue sin modo de tarea.
  - **Tests.** `test_trial_capabilities.py` (11): registro distribuido bloqueado, registro completo permite solo el preflight, una capacidad ausente bloquea, falta de autorización bloquea, una prueba por cada componente de la huella, cambio real de un fichero cambia exactamente su componente, entradas mal formadas, claves duplicadas y fichero ausente cierran la puerta, el módulo no puede escribir ni lanzar. Los tests que antes activaban `PREFLIGHT_ENABLED` parchean `preflight_gate`. Suite 625/625.
  - **Alcance y límites.** La puerta no mide nada: poblar el registro es un acto humano posterior (medición a través del mismo Boundary, control negativo, verificador independiente, tu aprobación) y no existe en este repositorio ninguna herramienta que lo haga automáticamente. La huella cubre código, manifiesto, kernel, arquitectura, bwrap y agente, no las dependencias dinámicas del host (el manifiesto las fija por hash al entregar, pero un cambio en ellas no invalida por sí solo la huella). El verificador independiente de una futura promoción debe ser un revisor sin acceso de escritura que ejecute la medición él mismo con un agente sintético; su informe se cita en `independent_verifier`.
  - **Estado de D8.** Sigue sin poder ejecutarse: faltan las siete capacidades y la autorización.


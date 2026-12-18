# B01.4 prioridad 9b — lanzador único: inventario y diseño (9b.0)

Estado: propuesta para aprobación, 2026-12-10. No hay código cambiado. Inventario realizado por lectura del código en d79bbd5 (dos exploradores de solo lectura y comprobación puntual), sin ejecutar probes. Ninguna afirmación de este documento amplía garantías: las 15 capacidades siguen not_verified; execution_allowed y boundary_verified false.

## 1. Alcance real

El plan hablaba de 15 probes, pero son 22 los scripts que construyen argumentos de Bubblewrap: 15 a partir de `trial_bwrap_probe.probe_command()`, 3 con argv propio (integration, minimal_runtime y active_runtime, que reutiliza el de minimal_runtime) y 4 que ya pasan por Boundary. evidence no lanza nada: hereda el lanzamiento de lifecycle. El runner real (`scripts/claude_trials.py`) no usa Bubblewrap.

## 2. Base actual de Boundary

`trial_bwrap_boundary.build_boundary` = `probe_command()[:-3]` (`--unshare-all --unshare-user --disable-userns --die-with-parent --new-session`, ro-bind de `/usr`, `/lib` y `/lib64`, `--proc`, `--dev`, `--tmpfs /tmp`, `--clearenv`, `--chdir /`) + `--cap-drop ALL` + `sealed_copy.mount_args` (tmpfs en `/atlas`, solo archivos de datos, `--remount-ro`) + `--seccomp <fd>` (memfd sellado, solo x86_64). El payload arranca con `anchor_mount.BOOTSTRAP`, que cierra los FD mayores que 2 y hace exec de python3 con entorno vacío. El digest cubre argv y bytes del programa seccomp.

Límites actuales: `Boundary(args)` acepta cualquier tupla de argumentos; `Boundary(base.args + ("--share-net",))` y `without_seccomp` se usan libremente; `execute()` solo sirve para el payload de huella propio (bloqueante, exige rc 0 y stderr vacío); destino y ejecutables de la copia sellada están fijados; `launch_fds` depende de que cada llamante lo use.

## 3. Inventario por probe

Columnas: P = propiedad; A = configuración actual (falta respecto a la base); O = objetivo; R = requisitos especiales; S = cambio de significado; H = evidencias históricas; C = criterio de aceptación de la migración.

### Grupo 1 — ya en Boundary

| Probe | P | A | O | R | S | H | C |
|---|---|---|---|---|---|---|---|
| boundary (I14) | equivalencia preflight/principal, evaluación de 10 capacidades | base completa (referencia) | base vía contrato nuevo | python3 de /usr; `standard_descriptors_only` admite [3] | ninguno | prioridades 1 y 6b | mismos checks y valores; controles negativos actuales reexpresados como variantes |
| host_decoys (I03/I05/I06) | señuelos en HOME real y /run/user | base + argv propio con BOOTSTRAP | base vía contrato | HOME y /run/user reales; control de montaje amplio vía `extra` | ninguno | prioridad 2 | `extra` pasa a variante experimental tipada; mismos checks |
| inherited_fds (I09) | 4 FD filtrados a propósito inutilizables | base + `pass_fds` extra | base + extensión tipada «FD heredados» | los FD deben llegar al sandbox | ninguno | prioridad 6a | control sin BOOTSTRAP como variante; mismos checks |
| seccomp (I09) | denylist con EPERM atribuible | base | base | x86_64; ptrace a hijo | ninguno | prioridad 6b | control sin seccomp como variante; mismos checks |

### Grupo 2 — compatibles (9b.3)

| Probe | P | A | O | R | S | H | C |
|---|---|---|---|---|---|---|---|
| sealed_copy (I04) | copia sellada inmutable ante escritor del mismo UID | base sin `--seccomp` | base | ninguno | ninguno: solo añade el filtro | B01.4 I04, 9a | mismos checks; `memfd_absent` sigue siendo cierto con el memfd del filtro |
| network (I08 loopback) | sin red salvo lo, connect bloqueado | probe_command sin cap-drop, seccomp, sellado ni BOOTSTRAP | base | el socket Unix por ruta vive en /tmp del host, tapado por `--tmpfs /tmp` (hueco ya conocido) | no material: el filtro no toca sockets | B01.2c | mismos errno por llamada, no solo PASS |
| network_external (I08) | receptores fuera de loopback y DNS | probe_command + `--share-net` en el control | base; control = variante `share_net` sobre los mismos args | IPv4 no loopback e IPv6 global | el control mejora: solo difiere una bandera | prioridad 4 | 13/13; el control alcanza los 4 receptores |
| processes (I05/I07/I09) | PID ns, HOME, entorno, FD, capacidades en 3 niveles | probe_command + cap-drop, entorno con secreto, sin BOOTSTRAP | base | los descendientes leen su código de `/proc/self/cmdline` | `secret_environment_absent` y `private_fd_absent` tendrán dos causas (clearenv/BOOTSTRAP y close_fds); hoy ya no prueban Bubblewrap | B01.2d | mismos checks; se documenta la doble causa y se añade control que la separe (9b.5) |
| fail_closed (I10) | bloqueo antes del payload | backend sustituido + `--bind` escribible para el marcador | base + extensión «backend» + extensión «marcador escribible» experimental | `args[0]` sustituido; stderr esperado | los escenarios namespace y montaje probarían el lanzador real; riesgo de bloqueo por causa ajena (falta de FD del filtro) mitigado por stderr exacto | prioridad 3 | cada escenario bloquea por el stderr esperado; el control válido crea el marcador |
| bind_mounts (I04/I06) | rechazo de bind mounts reales del mismo dispositivo | `probe_command()[:-6]` + binds del host rw/ro, inspección dentro | base + variante experimental «binds de host» (cerrada) | inspección del anclaje dentro del sandbox | ninguno: /atlas sellado es irrelevante para la medida | B01.4 I04/I06 | 6/6; control con mount_id constante sigue fallando |

### Grupo 3 — especiales con adaptador de captura (9b.4)

| Probe | P | A | O | R | S | H | C |
|---|---|---|---|---|---|---|---|
| lifecycle (I11/I12) | timeout, huérfano, límites stdout/stderr | probe_command + cap-drop + `--info-fd`; sin seccomp, sellado ni BOOTSTRAP | base + extensión «info_fd» vía adaptador | `_capture_fixed` fija `pass_fds=(info_w,)`; byte «G» por stdin; `getppid()==1`; sin `--as-pid-1` | ninguno si BOOTSTRAP conserva PID, PPID y stdin (hace exec in situ) | B01.2e, B01.3c | 45/45 checks iguales; PID 1 identificado por pidfd |
| evidence (I11/I15) | escritura continua B16 | hereda lifecycle | hereda | sink obligatorio | ninguno | B01.3d, I11 | 45/45 |
| invalid_output (I12) | salida inválida activa | como lifecycle | como lifecycle | `pgrep sleep 47` | ninguno | prioridad 7 | 30/30; control negativo sin contador igual |
| supervisor_crash (I11) | SIGKILL del supervisor | supervisor en proceso aparte, argv como lifecycle | base construida dentro del supervisor | memfd del filtro y sellados por proceso; tests parchean la cadena `'"--cap-drop", "ALL", "--info-fd"'` | ninguno; depende de `--die-with-parent`, que la base conserva | I11 | 10/10; control `--as-pid-1` reexpresado como variante experimental |
| supervisor_signals (I11) | SIGINT/SIGTERM reales | como crash | como crash | bwrap en su propia sesión | ninguno | prioridad 8 | 16/16; control sin manejador igual |

### Grupo 4 — especiales con variante experimental justificada (9b.4)

| Probe | P | A | O | R | S | H | C |
|---|---|---|---|---|---|---|---|
| filesystem (I01/I02/I03) | lectura de fixture, escritura denegada sobre un bind ro del host vivo, symlink externo | `--ro-bind <fixture host> /atlas` | base + variante experimental «fixture por bind ro» (no la copia sellada) | la fixture contiene un symlink que la inspección del anclaje rechaza | con copia sellada, `host_inventory_unchanged` sería trivial y los checks `external_symlink_*` no podrían prepararse: se perdería la propiedad | B01.2b | se mantiene el bind ro como variante declarada; mismos checks |
| integration (B01.3e) | plan de montajes `IsolationConfig`/`build_plan` de extremo a extremo | argv propio con `plan.mounts` por ruta | base + variante experimental «plan de montajes» | revalidación del plan dentro de `command` | con copia sellada, `plan_revalidated` y los digest de plan quedarían decorativos | B01.3e | variante declarada; 25/25 y digest de plan registrados |
| anchor_mount (B01.4a.2) | bind anclado de `/proc/self/fd/N` con identidad del host | `--ro-bind /proc/self/fd/N /atlas` | base sin copia sellada + variante «fuente anclada» | identidad dev/ino del host dentro | con tmpfs, `original_identity` no puede cumplirse | B01.4a.2 | variante declarada; 9/9 |
| immutable (I13) | perfil/lanzador/runtime inmutables, `--file` para ELF | base sin seccomp, destino `/immutable`, ejecutables | base con destino y ejecutables tipados; control sin `--disable-userns` como variante | `--ro-bind-data` falla execve (ENOENT) | ninguno; el filtro no deniega unshare | I13 | mismos checks; el control sigue creando un userns anidado |

### Grupo 5 — fuera de la base por diseño

| Probe | P | A | O | R | S | H | C |
|---|---|---|---|---|---|---|---|
| minimal_runtime (B01.4b.2) | ELF estático sin /usr, /lib, /proc ni /dev | argv propio mínimo | perfil experimental «raíz mínima»: sin la base de montajes; añade solo seccomp | sin python, así que no hay BOOTSTRAP posible | forzar la base anularía «sin /usr» y el ELF seguiría pasando: falso éxito silencioso | B01.4b.2 | 5/5; la raíz no contiene /usr |
| active_runtime (B01.4b.3-4) | entorno vacío, FD cerrados, rutas ausentes, inventario de raíz | reutiliza minimal_runtime | mismo perfil «raíz mínima» + seccomp | `close_range` (no denegado) | forzar la base rompería el probe por diseño | B01.4b.3-4 | 4/4 e inventario de raíz exacto |
| startup (probe) | Bubblewrap arranca | `probe_command` + echo | se queda como requisito previo, fuera del contrato | — | pasarlo por Boundary sería circular y lo haría depender de x86_64 | B01.2a | sin cambios; se añade un check aparte de arranque por Boundary |
| descendants (I07) | mismos resultados en hijo y nieto | parchea los constructores de 4 probes e inserta un relé tras `--` | relé insertado después de BOOTSTRAP mediante extensión «relé» | depende de nombres de constructor y forma del argv | hoy los relés intermedios corren antes de BOOTSTRAP y heredan todos los FD; tras la migración cambia qué estado de FD ven los intermedios | prioridad 5 | 31/31; `_relayed` sigue detectando un probe que se salte el contrato |

## 4. Riesgos detectados

1. **Falso éxito silencioso.** Forzar la base sobre minimal_runtime, active_runtime, anchor_mount, filesystem o integration haría que siguieran pasando mientras dejan de medir su propiedad. Mitigación: grupos 4 y 5 como perfiles o variantes declarados, y criterio de equivalencia por check y valor, no por PASS.
2. **Atribución doble.** Con BOOTSTRAP y `--clearenv`, los checks de entorno y FD de processes, filesystem y network tienen dos causas. Mitigación: controles que quiten una causa (9b.5) o documentar que el check no atribuye.
3. **Bypass del contrato.** Hoy `Boundary(args)` acepta cualquier argv. Si solo se añade un constructor nuevo, el antiguo sigue siendo una puerta trasera. Mitigación: Boundary deja de aceptar argv libre y se deriva de una especificación validada.
4. **Límite de Python.** Dentro del mismo proceso, ningún mecanismo de Python impide de forma absoluta que código malicioso construya un argv a mano. La separación es de interfaz, se verifica con tests estáticos y dinámicos y no es una frontera de seguridad frente a código hostil del propio repositorio. Así se documentará.
5. **Dependencia de plataforma.** Con seccomp en la base, en cualquier arquitectura distinta de x86_64 todos los probes migrados pasan a not_verified. Es fail-closed, pero amplía el alcance del fallo.
6. **Captura.** `_capture_fixed` fija `pass_fds=(info_w,)` y no puede pasar el filtro ni los sellados; `execute()` es bloqueante. Hace falta un adaptador nuevo que reciba un Boundary, sin tocar la semántica de cancelación por pidfd.
7. **Memfd por proceso.** crash y signals deben construir el Boundary dentro del proceso supervisor; sus tests parchean cadenas del código y habrá que reescribirlos como variantes.
8. **Huecos conocidos no resueltos.** Los señuelos en /tmp del host de filesystem, network (socket por ruta) y processes siguen tapados por `--tmpfs /tmp`. La migración no los arregla y no debe presentarse como si lo hiciera.
9. **Evidencias históricas.** Los resultados anteriores se obtuvieron con otros lanzadores. No se reescriben: cada entrada nueva cita el commit y el perfil, y los informes añaden el perfil y el digest del lanzador.

## 5. Diseño propuesto

1. **Especificación tipada.** `LaunchSpec` (dataclass congelada) con campos cerrados: `fixture` (sellada: entradas y descriptores), `sealed_target` y `executables` (solo destinos de una lista cerrada: `/atlas`, `/immutable`), `extensions` (tupla de tipos cerrados: `InfoFd(fd)`, `InheritedFds(fds)` y `Relay(depth)`) y `profile`. Boundary se construye solo a partir de una spec; argv y digest se derivan de ella, y el digest cubre spec, argv y programa seccomp. No se acepta ningún argv libre.
2. **Perfiles.** `production` = base completa sin variantes. Los perfiles experimentales forman un enum cerrado, cada uno con justificación escrita y ligado a un probe: `share_net`, `no_seccomp`, `no_bootstrap`, `no_userns_restriction`, `as_pid_1`, `host_binds` (lista cerrada de binds por probe), `ro_bind_fixture`, `anchored_source`, `mount_plan`, `minimal_root`, `backend_override` y `writable_marker`.
3. **Separación.** La construcción de perfiles experimentales vive en un módulo aparte (`trial_bwrap_experiments`) que el runner no importa. El constructor de producción rechaza cualquier perfil no `production`, y el lanzador comprueba el perfil antes de ejecutar. Habrá tests que demuestren que `claude_trials.py` no importa el módulo experimental ni construye argv de Bubblewrap; que la API de producción rechaza variantes, argumentos desconocidos, extensiones duplicadas o incompatibles, destinos fuera de lista y specs incompletas; y que una spec experimental cambia el digest y no la acepta el constructor de producción.
4. **Fail-closed.** Una extensión desconocida, una combinación incompatible (por ejemplo `minimal_root` con fixture en /atlas), un FD del filtro ausente o un host no x86_64 producen un error antes de lanzar, nunca un argv parcial.
5. **Adaptadores de lanzamiento.** `run(boundary, payload)` para probes de ejecución única (con `launch_fds` obligatorio) y una versión de `_capture_fixed` que recibe Boundary y extensiones para lifecycle y sus derivados. La semántica de cancelación por pidfd no cambia.
6. **Informes.** Los probes migrados añaden `launcher_profile` y `launcher_digest`; `schema_version` sube solo donde cambia la forma del informe.

## 6. Decisiones arquitectónicas que necesitan aprobación

- **D1.** Los grupos 4 y 5 se modelan como perfiles experimentales declarados (diseño 5.2) en lugar de forzarse a la base. Recomendado.
- **D2.** Ruptura de API: `Boundary(args)` deja de aceptar argv libre y todo pasa por `LaunchSpec`. Recomendado: es lo que cierra el bypass (riesgo 3).
- **D3.** startup queda fuera del contrato como requisito previo, y se añade un check aparte de arranque por Boundary. Recomendado.
- **D4.** Se acepta que en hosts no x86_64 los probes migrados den not_verified. Recomendado: es fail-closed.
- **D5.** Los señuelos tapados por /tmp (riesgo 8) quedan fuera de 9b y se registran como hueco. Recomendado: arreglarlos cambia probes, no el lanzador.
- **D6.** En descendants, el relé se inserta después de BOOTSTRAP, de modo que los procesos intermedios también tienen los FD cerrados. Recomendado; cambia lo que ven los intermedios y se documentará como cambio de significado.

## 7. Criterios de aceptación

Globales:
- Ningún script fuera del módulo del lanzador construye argv de Bubblewrap (test estático sobre `scripts/`), salvo startup.
- Cada probe migrado conserva exactamente el mismo conjunto de checks. Su valor se compara con el de antes de migrar sobre el mismo host (ejecución diferencial con una copia del commit base en un directorio temporal) y con sus controles negativos. Que ambos terminen en observed_success no basta.
- Cada cambio de significado aceptado figura en este documento y en ISOLATION.md con su justificación.
- Suite completa, `scripts/skills.py validate` y `scripts/acceptance.py` tras cada subfase; sin procesos residuales.
- Sin push, sin ejecución de Claude, sin habilitar ejecución real. execution_allowed y boundary_verified siguen false.

Por subfase:
- **9b.1** Contrato escrito (spec, perfiles, extensiones e incompatibilidades) y tests de rechazo en rojo.
- **9b.2** Implementación con tests unitarios en verde; boundary, host_decoys, inherited_fds y seccomp migrados sin cambios de valores.
- **9b.3** Grupo 2 migrado con comparación diferencial por check.
- **9b.4** Grupos 3, 4 y 5 migrados o declarados, cada uno con su perfil justificado y comparación diferencial.
- **9b.5** Todos los controles negativos expresados como perfiles experimentales, más los controles de doble causa del riesgo 2.
- **9b.6** Verificación independiente de equivalencia semántica (riesgos 1 y 3) y regresiones.
- **9b.7** ISOLATION.md y este documento consolidados; evidencias históricas intactas con su procedencia.

## 8. Tarea independiente T8 — SIGTERM en el runner real (I11)

Estado actual (`scripts/claude_trials.py`): ningún manejador de SIGTERM. Sin `max_calls`, `subprocess.run` no usa sesión propia ni mata el grupo; con `max_calls`, `trial_resources.supervise` usa `start_new_session` y `killpg` y captura KeyboardInterrupt. `main` escribe un checkpoint incomplete ante cualquier BaseException, pero un SIGTERM por defecto mata el proceso sin pasar por ahí. El preflight (`--help` y `--version`) se ejecuta fuera de cualquier frontera. Plan: instalar en el punto de entrada del runner un manejador de SIGTERM que siga el camino de KeyboardInterrupt; probarlo con señales reales contra un sustituto sintético del ejecutable de Claude (nunca Claude), en los dos caminos (con y sin `max_calls`): proceso hijo terminado, checkpoint incomplete y código de salida. I11 no se considera cerrado hasta tener esa evidencia y la del código compartido.

Estado (2026-12-10): plan ejecutado en 4cc7ce2 y fac28e2, con verificación independiente. Resultado en ISOLATION.md, «B01.4 — I11: SIGTERM ordenado en el runner real».

## 9. Contrato y política (9b.1)

Decisiones D1-D6 aprobadas por el usuario el 2026-12-10. Implementación del contrato: `scripts/trial_bwrap_launcher.py` (producción) y `scripts/trial_bwrap_experiments.py` (variantes). En 9b.1 solo se valida la especificación: todavía no se deriva ningún argv ni se lanza nada (eso es 9b.2).

**Especificación.** `LaunchSpec(fixture, info_fd=None, variants=())`, congelada y validada al construirse.
- `fixture` es una `SealedFixture`, creada con `sealed_fixture(directories, {ruta: memfd}, target, executables)`. Las rutas son relativas, sin `.`, `..`, componentes vacíos, NUL, salto de línea ni guion inicial. Los descriptores son enteros mayores o iguales que 3 y únicos. `target` solo admite `/atlas` o `/immutable`. `executables` debe ser un `frozenset` contenido en los archivos sellados.
- `info_fd` es la única extensión de producción.
- `variants` es una tupla de valores de un conjunto cerrado de 14 tipos: `ShareNet`, `NoSeccomp`, `NoBootstrap`, `NoUsernsRestriction`, `AsPid1`, `HostBinds` (de `HostBind`), `RoBindFixture`, `AnchoredSource`, `MountPlanSource`, `MinimalRoot`, `BackendOverride`, `WritableMarker`, `LeakedFds` y `Relay`. Cada uno valida sus parámetros: rutas absolutas normalizadas; destinos de bind que no pueden tapar puntos de la base; destinos de anclaje en `/atlas` o `/runtime`; plan de tipo `MountPlan`; profundidad de relé 1 o 2.

**Política (fail-closed, antes de que exista argv).**
- Se rechazan las variantes desconocidas o duplicadas y las cadenas sueltas.
- Debe haber exactamente una fuente de fixture: la copia sellada o una variante que la sustituya (`RoBindFixture`, `AnchoredSource`, `MountPlanSource` o `MinimalRoot`).
- `MinimalRoot` solo admite `NoSeccomp`; cualquier otra variante cambiaría su raíz mínima.
- Un mismo descriptor no puede usarse dos veces entre fixture, `info_fd`, anclajes y FD filtrados.

**Perfiles.** Sin variantes, el perfil es `production`; con variantes, `experimental:<nombres ordenados>`. Un perfil experimental exige una justificación escrita de al menos 10 caracteres, que queda guardada en el Boundary.

**Separación.**
- `Boundary` solo se crea con una llave privada del módulo: llamarlo directamente da TypeError o PermissionError, y el objeto es inmutable.
- `production(fixture=..., info_fd=None)` es la única entrada de producción y no acepta variantes ni argumentos extra.
- Las variantes solo se alcanzan por `trial_bwrap_experiments.build`. El módulo de producción no lo importa, y `claude_trials.py` no lo importa ni lo nombra, ni contiene `__import__` ni `bwrap` (test estático).
- `require_production` rechaza todo lo que no sea un Boundary de producción.

Límite: es una separación de interfaz verificada por tests, no una frontera contra código hostil del propio repositorio (riesgo 4).

**Cambio de la regla de separación (decisión D3 de B01.5, aprobada el 2026-12-18; pendiente de implementar).** La regla anterior dice que `claude_trials.py` no importa ni nombra el lanzador ni contiene `bwrap`. Pasará a esto: el runner importa solo el lanzador de producción y llama únicamente a `production` y a la nueva entrada `agent`; sigue sin poder importar `trial_bwrap_experiments`, y los tests comprueban además que no existe otra ruta de ejecución del agente fuera de la frontera. **Implementado en B01.5.3 (2026-12-18).** El runner importa `trial_bwrap_launcher` y `trial_bwrap_agent_delivery`; llama solo a `launcher.agent`, `launcher.run_preflight`, `launcher.synthetic_fixture`, `agent_delivery.delivered` y `agent_delivery.DeliveryError`; no importa ni nombra `trial_bwrap_experiments` ni `__import__`; y los tests exigen que no exista otra ruta de ejecución: ninguna llamada a `os.exec*`, `os.spawn*`, `os.system` o `os.popen`, ningún `subprocess` fuera del ayudante `git`, ningún `run_group` ni `supervise`, y, en un proceso real, que lo único que el runner lanza sean `git` y Bubblewrap. La regla anterior («no importa ni nombra el lanzador ni contiene `bwrap`») queda sustituida. Detalle en RUNNER-BOUNDARY.md, secciones 5.1 y 8.

## 10. Registro de subfases

**9b.1** (f788053). Contrato y política, con 20 tests de rechazo. Rojo observado: ImportError del módulo inexistente.

**9b.2**: implementación y migración del grupo 1.
- `Boundary.args` se deriva solo de la spec y parte de `startup.probe_command()[:-3]`, verificado contra `NAMESPACES`. Por encima de esa base se aplican, en este orden: `--cap-drop ALL`, los montajes de la fixture, `--seccomp`, `--info-fd` y las variantes añadidas al final.
- `digest()` cubre el perfil, el argv y los bytes del programa seccomp.
- `pass_fds()` devuelve los descriptores de la spec más el filtro rebobinado.
- `python()` lanza el payload a través de BOOTSTRAP, salvo con `NoBootstrap`.
- `runtime()` solo funciona con `MinimalRoot` y bajo `/runtime/`.
- Relay se rechaza hasta 9b.4.

Ajustes al contrato de 9b.1:
- `HostBind` usa `mode` (`ro`, `rw` o `dev`) en lugar de `writable`.
- Las variantes experimentales pueden tapar puntos de la base (salvo `/`), porque los controles de I14 lo necesitan; por ejemplo, `/usr` escribible y `--dev-bind /dev/zero /dev/null`.
- Hay dos variantes nuevas, `ExtraTmpfs` y `SealedFileOverride`. El conjunto cerrado pasa de 14 a 16 tipos.

Un test fija que el argv de producción es exactamente el de la antigua `build_boundary`.

Migrados boundary, host_decoys, inherited_fds y seccomp. Desaparecen `without_seccomp`, `launch_fds` y el `Boundary(args)` libre. Todos los controles negativos de esos probes y de sus tests son ahora variantes tipadas con justificación.

`launch_main` compara primero el digest y después exige producción. Así, `changed_boundary_refused` sigue rechazándose por diferencia de digest, como antes. Un test nuevo cubre el rechazo por perfil experimental cuando el digest coincide.

Comparación diferencial en este equipo, con la salida previa capturada antes de migrar:
- boundary: 6/6. Mismos checks y valores, y la misma evaluación de preflight y principal. Solo cambia el digest publicado, que ahora incluye el perfil.
- host_decoys: 9/9, idéntico.
- inherited_fds: 10/10, idéntico.
- seccomp: 54/54, idéntico.

Suite: 476/476, OK.

Observación de significado: en inherited_fds, la ejecución aislada usa ahora un perfil experimental (`leaked_fds`), porque filtrar descriptores no es una configuración de producción. Su argv es idéntico al de producción; solo cambian los descriptores pasados.

**9b.3**: migración del grupo 2.

`launcher.synthetic_fixture(root, files)` prepara, ancla y sella una fixture sintética privada para los probes cuya propiedad no la usa, porque la base de producción siempre monta una.

Cambios por probe:
- **network y processes**: producción.
- **network_external**: producción, y su control es `ShareNet` sobre la misma spec. Un test fija que el argv del control es el del aislado más `--share-net`, y nada más.
- **sealed_copy**: producción; añade el filtro seccomp.
- **fail_closed**: perfil experimental en todos sus escenarios:
  - siempre `WritableMarker`;
  - `BackendOverride` para backend ausente, no ejecutable o sin confinamiento;
  - `HostBinds` de una ruta inexistente para el montaje inválido.

  Ahora los escenarios de namespace y de montaje prueban el lanzador real con la base completa.
- **bind_mounts**: perfil experimental `HostBinds`, con el directorio base en modo rw, `/scripts` en modo ro y el bind de cada escenario. Su fixture sellada vive fuera del directorio que se compara por huellas.

En network, network_external y processes, el builder conserva su nombre (`probe_command` o `command`), ahora con un Boundary como primer argumento, para que descendants pueda seguir interceptándolo.

Comparación diferencial en este equipo frente a la salida previa capturada antes de migrar. Todos los probes dan los mismos checks y valores, y en fail_closed también los mismos motivos observados:

| Probe | Checks |
|---|---|
| sealed_copy | 10/10 |
| network | 14/14 |
| network_external | 13/13 |
| processes | 25/25 |
| fail_closed | 5/5 |
| bind_mounts | 6/6 |

descendants sigue en observed_success con 31/31 sobre los builders migrados. Suite: 476/476, OK.

Límites de la comparación:
- Los informes de network solo exponen booleanos, así que no se comparó el errno de cada llamada, como pedía el criterio de 9b.0. Exponerlo requeriría cambiar el payload; queda pendiente para 9b.6.
- En processes, `secret_environment_absent` y `private_fd_absent` tienen ahora una tercera causa (BOOTSTRAP), además de `--clearenv` y de `close_fds`. Se tratará en 9b.5.

**9b.4 (grupo 5)**: minimal_runtime, active_runtime y descendants.

Cambios:
- **minimal_runtime y active_runtime**: perfil experimental `minimal_root`, construido con `experiments.build(fixture=None, variants=(MinimalRoot(fd),), justification=...)` y lanzado con `boundary.runtime("/runtime/bin/probe")` y `pass_fds=boundary.pass_fds()`. `minimal.command(fd)` pasa a ser `minimal.boundary(fd)` más `minimal.command(boundary)`. Ahora llevan `--seccomp`, como se aceptó en el grupo 5. Ninguna llamada del ELF está en la denylist de `trial_bwrap_seccomp.py`: close_range (436), fcntl (72), access (21), open (2), getdents64 (217), close (3), write (1), execve (59) y exit (60).
- **Contrato**: `MinimalRoot` admite también `ExtraTmpfs`, además de `NoSeccomp`. Lo necesita el control negativo de inventario de raíz de active_runtime, que antes inyectaba `--dir /nombre` y `--tmpfs /tmp` como argv crudo antes de `--clearenv`. Ahora ambos casos son `ExtraTmpfs` tipados. Las entradas sobrantes («extra», «runtimex», «.x», «r») pasan a ser puntos de montaje tmpfs en lugar de directorios simples; para getdents64 son la misma entrada de la raíz, y el ELF las sigue rechazando con `root_inventory`. No se añadió ninguna variante nueva: el conjunto cerrado sigue en 16 tipos.
- **Relay (D6)**: `Boundary.python` implementa `Relay(depth)`. El argv queda `... -c BOOTSTRAP RELAY depth PAYLOAD args`, y `NoBootstrap` + `Relay` conserva el orden antiguo (`-c RELAY depth PAYLOAD`). El código del relé vive ahora en `launcher.RELAY`. descendants intercepta los builders: si el primer argumento es un Boundary, lo sustituye por la misma spec más `Relay(depth)`, construida con `experiments.build`. Si el builder devuelve argv crudo sin BOOTSTRAP (filesystem, todavía sin migrar), aplica la reescritura antigua tras `--`. `at_depth` rechaza un payload con BOOTSTRAP, para que nadie inserte el relé antes. El check `_relayed` sigue registrando solo los lanzamientos que pasan por el builder, y un argv sin el relé hace fallar el probe. El testigo de profundidad usa ahora un Boundary de producción (o con `Relay`) sobre una fixture sintética, en lugar de `probe_command()[:-3]`.
- **Arranque por Boundary (D3)**: `ProductionStartTests` lanza un payload trivial con `launcher.production` sobre `synthetic_fixture`. Lee la fixture y comprueba que solo quedan los descriptores estándar. El probe startup no cambia.

Comparación diferencial en este equipo, con la salida previa capturada antes de editar. Checks y valores idénticos, y ninguna otra clave del informe cambia:

| Probe | Checks |
|---|---|
| minimal_runtime | 5/5 |
| active_runtime | 4/4, `returncode` 0 |
| descendants | 31/31 |
| immutable | 6/6 |

Cambios de significado:
- minimal_runtime y active_runtime se ejecutan ahora bajo el filtro seccomp. El inventario de raíz sigue siendo exactamente `.`, `..` y `runtime`, sin `/usr`.
- En descendants, los relés intermedios arrancan con los FD mayores que 2 cerrados (D6). Un test real lo observa con un descriptor filtrado a propósito (`LeakedFds`): el relé situado tras BOOTSTRAP solo tiene 0, 1 y 2, y con el orden antiguo (`NoBootstrap`) hereda el filtrado. Antes de 9b.4, los intermedios heredaban todo lo que Bubblewrap dejara abierto. En los builders migrados el resultado fue idéntico, porque Bubblewrap no deja al hijo los FD de la fixture ni el del filtro. filesystem conserva el orden antiguo hasta que se migre en el grupo 4.

**9b.4 (grupo 3)**: adaptador de captura.
- `trial_bwrap_lifecycle._capture_fixed` solo acepta un `Launch(argv, pass_fds, profile)` construido desde un Boundary con `info_fd`, mediante `launch_factory` o `production_launch`. Rechaza el argv libre y los lanzamientos sin el FD de info antes de llamar a Popen.
- Los FD pasados son los de la fixture, el de info y el seccomp rebobinado.
- No cambian la identificación por pidfd, el byte «G» por stdin, la escritura continua ni la cancelación.

Migración por probe:
- lifecycle, evidence e invalid_output: producción, con `life.private_fixture`.
- supervisor_crash y supervisor_signals: construyen la fixture y el Boundary dentro del proceso supervisor. El control `--as-pid-1` de crash pasa a ser la variante tipada `AsPid1`; un test fija que su argv es el de producción más exactamente esa bandera.
- integration: solo se adaptó a la firma nueva. Su argv y sus FD no cambian (hay un test que lo fija); se migra con el grupo 4.

Comparación diferencial en este equipo (escritor delegado, con la salida previa capturada antes de editar):

| Probe | Checks | Observaciones |
|---|---|---|
| lifecycle | 45/45 idénticos | 60/60 campos idénticos, incluidos sha256 y bytes de stdout/stderr de los 5 modos |
| evidence | 45/45 | sin campo de observaciones |
| invalid_output | 30/30 | reason, retained_bytes y checkpoint idénticos |
| supervisor_crash | 10/10 | idénticas |
| supervisor_signals | 16/16 | idénticas |
| integration | 25/25 | sin campo de observaciones |

En invalid_output solo cambia `elapsed_seconds`: los casos cortos tardan unos 8 ms más, de forma sistemática en tres repeticiones, probablemente por el segundo exec de BOOTSTRAP. No se observó cambio de significado: PID, PPID, stdin, salidas y hashes son iguales.

Suite: 495/495, OK. Comprobación del padre: lifecycle 45/45 y suite completa OK.

Pendiente: los informes todavía no publican `launcher_profile` ni `launcher_digest` (diseño 5.6). Se añadirán en 9b.7 para todos los probes a la vez.

**9b.4 (grupo 4)**: filesystem, integration, anchor_mount e immutable.

Los cuatro pasan por Boundary y lanzan el payload con `Boundary.python` (BOOTSTRAP delante) y `pass_fds=boundary.pass_fds()`. Ya no construyen argv de Bubblewrap. Tres son perfiles experimentales por diseño (D1), cada uno con una sola variante y una justificación escrita:
- **filesystem**: `experimental:ro_bind_fixture`, con `RoBindFixture(fixture)`. `filesystem.boundary(fixture)` construye el Boundary y `probe_command(boundary, external, evidence)` el argv. Se conserva el bind ro del host vivo: la fixture contiene el symlink externo y, con una copia sellada, `host_inventory_unchanged` sería trivial.
- **integration**: `experimental:mount_plan`, con `MountPlanSource(plan)` e `info_fd`. `integration.boundary(config, plan, fd)` ejecuta `mounts.revalidate(config, plan)` antes de construirlo, y `command(boundary, host_ns, protected)` da el argv. La captura usa `life.launch_factory`, así que el adaptador comprueba que el argv procede de un Boundary con `--info-fd`, y ya no existe el `Launch` crudo. Los digest del plan (`config_sha256`, `inventory_sha256` y `runtime_sha256`) se siguen registrando en `synthetic-observation.json`. Un test fija que una deriva del plan entre la comprobación de `run` y la construcción del Boundary aborta antes de lanzar.
- **anchor_mount**: `experimental:anchored_source`, con `AnchoredSource(fd, "/atlas")`. `anchor_mount.boundary(fd)` y `command(boundary)`, que toma dev e ino del descriptor de la spec. El texto de `BOOTSTRAP` no cambia. El módulo importa `trial_bwrap_experiments` en el momento de la llamada, porque el lanzador importa este módulo para BOOTSTRAP y un import en el nivel de módulo sería circular.
- **immutable**: `production`, con `sealed_fixture(..., target="/immutable", executables={runtime/bin/probe})`. El ELF se entrega con `--file`. El control negativo es `experimental:no_userns_restriction`: un test fija que su argv es el de producción sin `--unshare-user` ni `--disable-userns`, y nada más.

descendants no cambia: como `filesystem.probe_command` recibe ahora un Boundary, la reescritura heredada tras `--` ya no la usa ningún probe. Un test nuevo fija que filesystem se relé con `Relay` después de BOOTSTRAP y conserva `ro_bind_fixture`. La función `at_depth` y el docstring de `trial_bwrap_descendants.py` todavía la mencionan como camino de filesystem. Ese archivo quedaba fuera de la superficie de esta subfase y se actualizará en 9b.7.

Comparación diferencial en este equipo, con la salida previa capturada antes de editar. Checks, valores y estado son idénticos, y ninguna otra clave del informe cambia:

| Probe | Checks |
|---|---|
| filesystem | 13/13 |
| integration | 25/25 |
| anchor_mount | 9/9 |
| immutable | 6/6 |
| descendants | 31/31 |
| evidence | 45/45 |

Cambios de significado:
- Los cuatro probes se ejecutan ahora bajo el filtro seccomp. filesystem e integration ganan además `--cap-drop ALL` y BOOTSTRAP; anchor_mount e immutable ya los tenían. En integration cambia el orden del argv: `--info-fd` va después de `--chdir /` y de `--seccomp`, en lugar de ir antes de `--clearenv`. Bubblewrap no depende de ese orden, y el PID 1, el PPID y el byte «G» por stdin no cambian, porque BOOTSTRAP hace exec in situ.
- En immutable, `nested_userns_denied` sigue atribuyéndose a `--disable-userns`: el filtro no deniega `unshare`, y el control sin la restricción sigue creando un userns anidado (test real).
- En filesystem e integration, el payload arranca ahora con los FD mayores que 2 cerrados y con entorno vacío (BOOTSTRAP). Ninguno de sus checks mide descriptores ni entorno, así que no aparece una causa doble nueva. En anchor_mount, `anchor_fd_absent` se atribuía a dos causas (Bubblewrap y BOOTSTRAP). El control de 9b.5 demostró que solo hay una: BOOTSTRAP.

Suite: 502/502, OK. Excluye `tests/test_claude_trials_signals.py`, un archivo sin versionar de la tarea T8 que apareció durante esta subfase y no pertenece a ella; sus 4 fallos no dependen de este cambio. `skills.py validate` y `acceptance.py` dan OK, y no quedan procesos bwrap residuales.

**9b.5 (processes)**: atribución de `private_fd_absent` y `secret_environment_absent`. Se añadieron controles experimentales (`LeakedFds` del FD privado y `NoBootstrap`, con justificación) y tests reales:
- Con el FD privado filtrado a propósito y sin bootstrap, el padre lo ve. El detector funciona y Bubblewrap no cierra el descriptor por sí solo.
- Con el FD privado filtrado y con bootstrap, ningún nivel lo ve. Es BOOTSTRAP quien lo cierra.
- Sin bootstrap y sin filtrar nada, el secreto sigue ausente en los tres niveles. `--clearenv` basta para ese check.

Hallazgo: en hijo y nieto, `private_fd_absent` sigue siendo verdadero aunque el padre vea el descriptor filtrado. El payload los lanza con el `close_fds=True` por defecto de `subprocess.run`. En esos dos niveles, el check mide el payload y no el aislamiento. El informe no cambia (25/25); el alcance se documenta aquí.

**9b.6 (estático)**: `SingleLauncherTests` falla si un script fuera del lanzador escribe opciones de Bubblewrap. Las excepciones permitidas son startup (D3) y `sealed_copy.mount_args`, que solo consume el lanzador. Se comprobó que detecta un script infractor de prueba.

**9b.5 (cierre)**: controles negativos y doble causa.
- **anchor_mount.** El control `anchored_source+no_bootstrap` (justificado y solo para tests) da `anchor_fd_absent` falso. El resto de checks sigue verdadero. Bubblewrap no cierra el descriptor anclado del que monta `/atlas`, así que la única causa del check es BOOTSTRAP. Esto corrige la nota de 9b.4 (grupo 4), que daba dos causas.
- **Inventario.** Todos los controles negativos son perfiles experimentales tipados que se construyen con `experiments.build`. La búsqueda de entonces solo encontró aserciones de lectura, pero se le escapó un control de immutable que alteraba `sealed_copy.mount_args` para quitar `--remount-ro`. Lo detectó el verificador de 9b.6 (F2) y ahora es la variante tipada `NoRemountRo`.

| Probe | Control | Variante |
|---|---|---|
| boundary | red, montajes host, tmpfs, sustitución de fichero sellado, sin seccomp, sin restricción de userns | `ShareNet`, `HostBinds`, `ExtraTmpfs`, `SealedFileOverride`, `NoSeccomp`, `NoUsernsRestriction` |
| network_external | red compartida | `ShareNet` |
| host_decoys | montajes host amplios | `HostBinds` |
| inherited_fds | FD filtrado sin bootstrap | `LeakedFds` + `NoBootstrap` |
| processes | atribución de FD y entorno | `LeakedFds` + `NoBootstrap` |
| anchor_mount | atribución de `anchor_fd_absent` | `NoBootstrap` |
| seccomp | sin filtro | `NoSeccomp` |
| immutable | userns anidado | `NoUsernsRestriction` |
| supervisor_crash | init ejecutado como PID 1 | `AsPid1` |
| fail_closed | backend o montaje inválidos | `BackendOverride`, `HostBinds`, `WritableMarker` |
| active_runtime | entradas extra en la raíz | `MinimalRoot` + `ExtraTmpfs` |
| descendants | FD filtrado en el relé | `LeakedFds` + `NoBootstrap` + `Relay` |

Ninguna doble causa del riesgo 2 queda sin atribuir:
- **processes:** atribuido en el commit cac9965.
- **anchor_mount:** atribuido en esta entrada.
- **filesystem, integration y network:** no miden descriptores ni entorno.

Límite: en hijo y nieto de processes, `private_fd_absent` mide el `close_fds` del payload, no el aislamiento (documentado en cac9965).

**9b.6 (network)**: el payload publica el errno simbólico de cada intento en `observations.errno`, con `None` si la operación tuvo éxito. El inventario de checks no cambia. Un control de test sin seccomp y sin bootstrap (`no_bootstrap+no_seccomp`), que se diferencia del lanzamiento anterior a 9b en que conserva la fixture sellada y `--cap-drop ALL`. El verificador de 9b.6 repitió la prueba con el argv exacto anterior a 9b y obtuvo los mismos errno, da los mismos checks y errno que producción.

Errno observados en este equipo:

| Intento | Errno |
|---|---|
| TCP sobre IPv4 e IPv6 | `ECONNREFUSED` |
| Socket Unix abstracto | `ECONNREFUSED` |
| Socket Unix por ruta | `ENOENT` |
| UDP sobre IPv4 e IPv6 | el envío tiene éxito, pero el receptor del host no registra actividad |

Esto cierra el pendiente de la comparación de 9b.3.

**9b.7 (huella en informes)**: cada informe de probe registra los lanzamientos de Bubblewrap que hizo de verdad. Cierra el pendiente de 9b.3 y el punto 5.6 del diseño.

Qué cambia:
- `launcher.recording()` abre un contexto y devuelve una lista de pares `{"profile", "digest"}`. Los pares idénticos aparecen una vez, en el orden en que se vieron. Las grabaciones anidadas reciben todas el lanzamiento. Fuera de un contexto no se guarda nada, y la grabación no modifica argv, descriptores ni digest: es una copia pasiva.
- La grabación ocurre en `Boundary.python()` y `Boundary.runtime()`, no en `pass_fds()`. Se revisaron todas las llamadas de los probes y cada argv construido se lanza a continuación. Grabar en `pass_fds()` atribuía mal los lanzamientos de descendants: el envoltorio construye el argv con un Boundary con `Relay`, mientras el probe sigue pasando los descriptores del Boundary original. Con la grabación en el argv, el informe muestra `experimental:relay+ro_bind_fixture`, que es lo que se ejecutó.
- `launcher.reports_launches` decora la función principal de cada uno de los 24 probes con `__main__`, es decir, todos salvo startup, que queda fuera del contrato (D3) y no se registra. Añade la clave `launches`. Una lista vacía significa que no se lanzó nada, por ejemplo cuando startup falla. Si un proceso hijo lanzó pero su registro no llegó o era inválido, el informe lleva `"launches": null` y `launches_unavailable` con el motivo.
- En anchor_mount, sealed_copy y seccomp, el lanzador los importa, así que el decorador se aplica en tiempo de llamada mediante `_probe`.

Procesos aparte:
- **abrupt**: el `--worker` añade `launches` a la línea JSON de preparación que ya imprimía.
- **supervisor_signals**: el supervisor lo añade a su JSON final.
- **supervisor_crash**: el supervisor muere por SIGKILL antes de imprimir nada, así que escribe una línea `{"launches": [...]}` en cuanto construye el lanzamiento. Para leerla, su stdout pasa de DEVNULL a PIPE, con una lectura no bloqueante tras su muerte.
- En los tres casos, el padre valida la entrada con `launcher.adopt`. Solo acepta pares con exactamente esas dos claves, un perfil de la lista cerrada y un digest de 64 caracteres hexadecimales. Después la mezcla en su registro.

Esquema: `schema_version` no cambia. Ninguna clave existente cambia de forma; solo se añaden `launches` y, si hace falta, `launches_unavailable`. Se sustituye el par `launcher_profile` y `launcher_digest` previsto en 5.6 por una lista, porque la mayoría de los probes lanzan más de un Boundary: controles, variantes y relés.

El digest incluye los números de descriptor de la fixture y del filtro. Por eso dos lanzamientos con la misma spec y los mismos números dan el mismo par, y la lista cuenta configuraciones distintas, no ejecuciones. Por ejemplo, lifecycle registra una sola entrada para sus cinco modos.

Limpieza: en `trial_bwrap_descendants.py` se eliminaron `at_depth`, la reescritura de argv crudo tras `--` y la constante `PYTHON`, porque desde 9b.4 ningún builder devolvía argv crudo. El envoltorio rechaza ahora un builder llamado sin Boundary. Sus dos tests se sustituyeron por uno que fija ese rechazo, y el docstring se actualizó.

Tests: `RecordingTests` en el lanzador, con un lanzamiento real de producción, inercia fuera del contexto, deduplicación y anidamiento, atribución al Boundary que construyó el argv, validación de `adopt` y la clave del informe. Rojo observado: `AttributeError` en 6 de 6 tests. `tests/test_trial_bwrap_launches.py` cubre el inventario de los 24 probes, la lista vacía sin startup y lanzamientos reales: network da `production` y su control `no_bootstrap+no_seccomp`; filesystem, `ro_bind_fixture`; descendants incluye los perfiles con `relay`; abrupt y supervisor_signals, `production` desde el hijo; supervisor_crash da `production`, y `as_pid_1` aparece solo en la ejecución de control.

Comparación diferencial en este equipo. Se ejecutó cada probe con el código de HEAD (c598f17) y con el cambio, ignorando solo `elapsed_seconds`. Checks, estado y el resto de claves son idénticos; la única clave nueva es `launches`:

| Probe | Checks | Entradas | Perfiles registrados |
|---|---|---|---|
| abrupt | 8/8 | 1 | production |
| active_runtime | 4/4 | 1 | minimal_root |
| anchor_mount | 9/9 | 1 | anchored_source |
| backend | etapas idénticas | 4 | production, ro_bind_fixture |
| bind_mounts | 6/6 | 5 | host_binds |
| boundary | 6/6 | 2 | production, host_binds |
| descendants | 31/31 | 11 | production, relay, ro_bind_fixture, relay+ro_bind_fixture, share_net, relay+share_net |
| evidence | 45/45 | 1 | production |
| fail_closed | 5/5 | 5 | writable_marker, backend_override+writable_marker, host_binds+writable_marker |
| filesystem | 13/13 | 1 | ro_bind_fixture |
| host_decoys | 9/9 | 1 | production |
| immutable | 6/6 | 1 | production |
| inherited_fds | 10/10 | 2 | leaked_fds, leaked_fds+no_bootstrap |
| integration | 25/25 | 1 | mount_plan |
| invalid_output | 30/30 | 1 | production |
| lifecycle | 45/45 | 1 | production |
| minimal_runtime | 5/5 | 1 | minimal_root |
| network | 14/14 | 1 | production |
| network_external | 13/13 | 2 | production, share_net |
| processes | 25/25 | 1 | production |
| sealed_copy | 10/10 | 1 | production |
| seccomp | 54/54 | 2 | production, no_seccomp |
| supervisor_crash | 10/10 | 1 | production |
| supervisor_signals | 16/16 | 1 | production |

Los perfiles experimentales se muestran sin el prefijo `experimental:`. La primera ejecución de referencia de invalid_output falló en `line_too_large_sandbox_terminated` con el código sin cambios. Dos repeticiones posteriores con el mismo código dieron 30/30, y la tabla usa la primera de ellas. Ese fallo no se atribuye a este cambio, pero queda registrado como posible intermitencia. En el mismo equipo corría a la vez otro verificador de solo lectura.

**9b.6 (verificación independiente)**: un verificador de solo lectura comparó la versión anterior al lanzador (4f8e169) con c598f17, ejecutando cada probe desde instantáneas `git archive`. Sin bloqueantes; S1, S2 y S3 superados.

Resultados:
- **Comparación de informes.** Los 22 probes que existen en ambas versiones dan los mismos checks, con los mismos valores y el mismo estado. Las únicas diferencias de informe estaban ya documentadas:
  - el digest de boundary;
  - `elapsed_seconds` de invalid_output;
  - `observations.errno` en network.
- **Ablaciones.** El verificador forzó `NoBootstrap`, `NoSeccomp` o ambos en cada Boundary.
  - Solo cambian los checks documentados: `anchor_fd_absent` y los de inherited_fds sin bootstrap, y los `*_denied` de seccomp sin filtro.
  - boundary falla cerrado en cuanto el perfil deja de ser de producción.
  - minimal_runtime rechaza `NoBootstrap` desde la spec.
  - Ningún otro check debe su valor al filtro o al bootstrap.
- **Controles negativos.** Siguen fallando cuando deben.
- **Costuras de test** (`make_boundary`, `bootstrap=False`, `leak_private_fd`). Solo las alcanzan los tests: el runner no importa ningún módulo de Bubblewrap.

Hallazgos no bloqueantes y su tratamiento:

| Hallazgo | Descripción | Corrección |
|---|---|---|
| F1 | Producción no comprobaba que los FD de la fixture fueran memfd sellados | `pass_fds()` exige ahora en cada lanzamiento los sellos de `sealed_copy.SEALS`, y rechaza un fichero normal |
| F2 | Un test alteraba `mount_args` y el lanzamiento seguía diciendo `production` | `_derive` exige que los argumentos de la fixture terminen en `--remount-ro <destino>`. El control de immutable usa la variante tipada `NoRemountRo` (perfil `experimental:no_remount_ro`), que exige una fixture sellada. La lista cerrada pasa a 17 variantes |
| F3 | Texto inexacto del control de network | Corregido arriba |
| F4 | Tests de separación débiles | El escaneo estático acepta también comillas simples, cubre más opciones (`--setenv`, `--symlink`, `--bind-try`, `--add-seccomp-fd`, `--userns`…) y en sealed_copy exime solo `mount_args`. Un test comprueba que importar `claude_trials` no carga ningún módulo de Bubblewrap ni del lanzador |
| F5 | Los informes no publicaban perfil ni digest | Resuelto en 9b.7 (`launches`) |

Todos los tests nuevos fallaron antes de la corrección, salvo los de F4: el código ya cumplía la regla y lo que faltaba era que el test lo vigilara.

Tras la corrección, los 24 probes dan observed_success con todos sus checks y la suite completa pasa (OK), sin procesos ni directorios residuales.


## 11. Cierre de la prioridad 9b

Criterios globales (sección 7):

| Criterio | Estado | Evidencia |
|---|---|---|
| Solo el lanzador construye argv de Bubblewrap | Cumplido | `SingleLauncherTests`, con excepciones startup (D3) y `sealed_copy.mount_args`. Desde 9b.6 detecta comillas simples y opciones poco comunes |
| Mismos checks y valores antes y después, con controles negativos | Cumplido | Comparación de cada subfase y del verificador de 9b.6 (22 probes), más las ablaciones |
| Cambios de significado documentados | Cumplido | Sección 10 y la sección de cierre en ISOLATION.md |
| Suite, validate y acceptance.py tras cada subfase, sin residuos | Cumplido | Sección 10 |
| Sin ejecución de Claude ni ejecución real; execution_allowed y boundary_verified en false | Cumplido | Todos los informes |
| Sin push | Cumplido salvo excepción autorizada | El usuario autorizó expresamente un push y la actualización de la PR #1 el 2026-12-10 (`ca518b9`). Los commits posteriores siguen solo en local |

Por subfase:

| Subfase | Commits |
|---|---|
| 9b.0 | 4f8e169 |
| 9b.1 | f788053 |
| 9b.2 | 604d5b0 |
| 9b.3 | 86a6fb3 |
| 9b.4 | c02e192, bc86dc3, 4db8ac8 |
| 9b.5 | cac9965, c46c9f4 |
| 9b.6 | cac9965 (test estático), c598f17, 7987d8d |
| 9b.7 | 6b26dea y este documento |

T8 (I11 en el runner): 4cc7ce2 y fac28e2. La integración de B01.4c.1 está en ca518b9.

Límites que siguen abiertos:
- Las 15 capacidades siguen en not_verified. El lanzador único reduce la superficie de error, pero no acredita la frontera: todo se ha medido con fixtures sintéticas en un solo equipo (Linux 7.0.0-44, x86_64, bwrap 0.9.0).
- Arquitecturas distintas de x86_64 quedan en not_verified (D4).
- Señuelos ocultos por el tmpfs de `/tmp` fuera de alcance (D5).
- En hijo y nieto de processes, `private_fd_absent` mide el payload, no el aislamiento.
- B01.4c.2 está cubierto por supervisor_crash (ver ISOLATION.md). El respaldo físico independiente de B16 sigue pendiente: es una acción del usuario.

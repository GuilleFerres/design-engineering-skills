# ADR-0001: frontera de confianza del mismo UID (B01.5.5)

- **Estado:** aceptada por el usuario el 2026-12-21 (ronda 4, decisión 1).
- **Alcance:** primera versión de la frontera del runner real (`scripts/trial_bwrap_launcher.py`, `claude_preflight.py`).
- **No es** una autorización para promover `sealed_delivery`, ejecutar el preflight real ni remedir.
- Documentos relacionados: `RUNNER-BOUNDARY.md` (5.11 y 5.14 investigaciones del mismo UID; 5.15 scope; 5.19 verificación).

## Contexto

El agente se ejecuta como el mismo usuario que el runner, dentro de Bubblewrap. Las investigaciones T9 y T15 mostraron que un proceso **host** del mismo UID puede escribir en `/proc/<pid>/mem` de los procesos del sandbox (y que el modo 0100 del ejecutable lo mitiga solo parcialmente). La decisión es qué se promete frente a ese residual.

## Decisión

**Opción A, con una frontera de confianza explícita y limitada.** El objetivo principal es **proteger al host frente a un agente potencialmente malicioso o comprometido**.

| Se considera confiable | Fuera del alcance de esta versión | Dentro del alcance (se defiende) |
|---|---|---|
| El host, el runner, el usuario que lo administra y los procesos externos que el agente no controla | Procesos host maliciosos independientes que ya tienen los permisos del mismo UID; un host o administrador `root` comprometido | El agente, todo proceso que cree, y cualquier proceso o recurso que pueda **alcanzar mediante canales de comunicación** |

La exclusión **no** cubre a un proceso al que el agente pueda llegar. Si el agente obtiene una vía hacia un proceso host del mismo UID (un socket, un descriptor heredado, un fichero compartido escribible, el bus de systemd, el sistema de ficheros del host, la red), ese proceso pasa a estar dentro del alcance y la vía es un defecto de la frontera.

### Qué hay que cumplir para que la exclusión sea honesta

Estas propiedades son las que se demuestran con tests (T23) y las que invalidarían la decisión si dejasen de cumplirse:

1. El agente no ve ni señala procesos del host (espacio de PIDs propio).
2. El agente no tiene red ni otro canal hacia el host: espacio de red propio y, además, `socket()` y `socketpair()` solo admiten las familias `AF_UNIX`, `AF_INET`, `AF_INET6` y `AF_NETLINK`. Las demás se rechazan con `EPERM`, porque algunas no dependen del espacio de red y alcanzan al host (`AF_VSOCK` llega a procesos del host; `AF_BLUETOOTH`, a sus dispositivos). *Corregido el 2026-12-21 tras la verificación independiente de la ronda 4: la versión anterior de esta propiedad solo decía «no tiene red» y el agente alcanzaba un proceso del host por `AF_VSOCK`.*
3. El agente no tiene descriptores heredados más allá de los previstos y cerrados por el bootstrap.
4. El agente no escribe en ninguna ruta del host que otro proceso del mismo UID lea o ejecute (solo tmpfs y el HOME efímero).
5. El agente no alcanza el gestor de systemd del usuario ni D-Bus, ni cgroupfs, ni puede modificar los límites de su scope ni salir de él.
6. El agente no gana privilegios (`NoNewPrivs`, capacidades vacías, seccomp).
7. Terminación y limpieza: cuando el runner muere, el agente muere con él o queda acotado en tiempo por el scope.

## Qué es y qué no es `sealed_delivery`

`sealed_delivery` garantiza que el ejecutable que corre el agente es el que el manifiesto fija (copia sellada, hash comprobado dentro del sandbox, `/agent` de solo lectura). **No** protege frente a un host comprometido, frente a otro proceso malicioso del mismo UID, ni frente a `root`: esa parte es la exclusión de esta decisión. Ningún informe, README ni registro debe presentarla como tal.

## Alternativas descartadas por ahora

- **E4 (una sola copia, 0500 → hash → 0100 → `exec`, sin `--remount-ro`).** Cierra `/proc/<pid>/mem` frente a un proceso del mismo UID, pero cambia el montaje de solo lectura que exige hoy el detector y toca la comprobación del hash. El usuario decidió **no adoptarla** ni debilitar la comprobación interna del hash.
- **B (solo modo 0100 con copia de verificación aparte).** Parcial (5.14); no cubre al supervisor de `bwrap`, la ventana previa al `prctl` ni la política Yama del host.
- **C (usuarios independientes o máquinas virtuales).** Aislamiento fuerte frente a procesos del mismo UID. Aplazada a la hoja de ruta.

No se continúa investigando la ventana del supervisor frente a procesos host maliciosos independientes, salvo que exista una vía alcanzable desde el propio agente.

## Riesgos residuales conocidos (aceptados para esta versión)

| # | Riesgo | Por qué se acepta |
|---|---|---|
| R1 | Un proceso host malicioso del mismo UID puede escribir en `/proc/<pid>/mem` del bootstrap o del agente y alterar lo que se ejecuta | Fuera del modelo (proceso host independiente del mismo UID) |
| R2 | Ese mismo proceso puede cambiar los límites o el scope del agente (`systemctl --user set-property`, cgroupfs delegado) | Idem; el administrador confiable puede modificar sus propios scopes |
| R3 | `root` o un host comprometido anula toda la frontera | Fuera del modelo |
| R4 | Las evidencias persistentes y su cadena sin firma no resisten a un escritor del mismo UID (ver 5.18) | Idem; se mitiga con una referencia externa del último hash, que a su vez no resiste a un host comprometido |
| R5 | Valores de memoria provisionales (agregados, incluyen tmpfs) hasta el preflight real | Decisión 2 de la ronda 4 |
| R6 | Otros hosts, otras versiones de systemd o cgroup v1 no se han verificado | Declarado en 5.15 y 5.19 |

Cualquier riesgo nuevo que invalide una garantía dentro del alcance se comunica antes de cerrar la tarea.

## Hoja de ruta

**Aislamiento reforzado (futuro, sin fecha ni autorización):** ejecutar el agente como usuario independiente (subuid o cuenta de servicio) o en una máquina virtual, con el runner en otro dominio de confianza. Sería la vía para ampliar el modelo a procesos host del mismo usuario. Requiere su propia decisión del usuario, una investigación de despliegue y nuevas pruebas.

## Consecuencias

- La documentación y los informes dicen explícitamente a quién protege `sealed_delivery` y a quién no.
- T23 demuestra las propiedades 1 a 7 de forma ejecutable; una regresión en cualquiera es un defecto de seguridad dentro del alcance.
- Esta decisión se revisa si el agente obtiene una vía alcanzable hacia el host, si cambia el modelo de despliegue (por ejemplo, ejecución en un equipo compartido) o si se quiere ofrecer la garantía frente a procesos del mismo usuario.

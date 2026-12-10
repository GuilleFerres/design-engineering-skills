# B01.5 — Runner real sobre la frontera de producción

Estado: B01.5.0 (inventario y diseño). No hay código, no se ha ejecutado Claude y la ejecución real sigue deshabilitada. Las decisiones D1–D8 están pendientes de aprobación del usuario.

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
| D4 | Entrega del ejecutable | (a) bind de solo lectura anclado del binario versionado exacto (`/proc/self/fd/N`), con SHA-256 comparado con un manifiesto fijado por versión antes de cada lanzamiento; (b) copia sellada, imposible por los 300 MB; (c) solo una lista de versiones permitidas | (a). Las dependencias dinámicas ya vienen de `/usr`, `/lib` y `/lib64` de la base. Una versión nueva exige actualizar el manifiesto y volver a verificar |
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

## 6. Subfases propuestas (si se aprueba)

- **B01.5.1** Contrato de `agent()` y tests en rojo: campos, incompatibilidades y rechazo de argv libre.
- **B01.5.2** Manifiesto y anclaje del ejecutable (D4), con un sustituto sintético.
- **B01.5.3** Runner: preflight y lanzamiento por el mismo Boundary, entorno por lista positiva y tests de señales adaptados.
- **B01.5.4** Registro de capacidades y puerta en código (D6, D7).
- **B01.5.5** Verificación independiente y documentación. Ninguna capacidad se promueve sin tu decisión.

## 7. Riesgos

- **Rotura de la separación.** El runner pasaría a cargar el lanzador. Mitigación: tests de import dinámico y de las entradas permitidas.
- **Cambios de versión.** La CLI cambia de versión casi a diario. Mitigación: manifiesto por versión y bloqueo ante cualquier hash desconocido.
- **Falso verde.** El sustituto sintético no prueba el comportamiento del binario real (D8).
- **Seccomp.** El filtro denylist no se ha comparado con el perfil de syscalls del binario real; podría bloquearlo. Solo se sabría con D8 (b).
- **Tests de señales.** Dependen hoy de PATH y del preflight en el host, así que tendrán que adaptarse.

# B01 — diseño de aislamiento técnico (propuesta)

Fecha: 3 diciembre 2026. Base: 2524bfcd0437ab0af5fc95e30007400280e3efc6. No implementado ni validado en el host del usuario. Complementa [autorización](../../policies/authorization.md), [arquitectura](../../ARCHITECTURE.md) y [B16](STORAGE.md).

## Diagnóstico del ejecutor actual

En scripts/claude_trials.py, prepare crea Atlas temporal e instala paquetes; snapshot/changes compara archivos antes y después. execute resuelve Claude mediante PATH, configura perfil dedicado y llama al binario incluso para --help y --version. child_environment copia todo el entorno padre antes de ajustar variables concretas. El perfil limita herramientas y MCP, pero no restringe por sí mismo syscalls, filesystem, red, procesos hijos, credenciales heredadas o descriptores. Un snapshot final no detecta necesariamente cambios revertidos ni efectos fuera de Atlas. El supervisor de recursos no es mediador ni sandbox. La denegación de Glob al padre observada en DESIGN-SYSTEM-AUDIT-POS no acredita frontera de SO. No se afirma que se haya explotado ninguna ruta.

## Decisión candidata

Linux primero (entorno de laboratorio); evaluar un lanzador basado en namespaces y montajes de solo lectura, con backend de aislamiento verificable y sin fallback inseguro. Bubblewrap es candidato, no dependencia aprobada ni instalación realizada. Si el host no permite construir y verificar la frontera, bloquear. macOS requiere backend y validación separados; no equiparar compatibilidad POSIX a aislamiento. No cambiar el comportamiento actual en esta fase documental.

Separar tres dominios:
- Supervisor confiable: prepara fixture, selecciona ejecutable/configuración explícitos, abre evidencia privada y valida el aislamiento antes de iniciar cualquier proceso del agente. No comparte checkout ni almacén B16 con el hijo.
- Proceso no confiable: Atlas y runtime mínimos de solo lectura; HOME y temporales efímeros y acotados, sin acceso a HOME real, /run de host, sockets de agentes, dispositivos innecesarios, repositorio, perfiles normales ni almacenamiento privado. Sin capacidades elevadas, escalada, herencia de descriptores ajenos o acceso a procesos de host. Aplicar frontera también a preflight y descendientes.
- Transporte de proveedor futuro: fuera de la primera fase offline. No habilitar red general para que funcione Claude. Diseñar posteriormente canal explícito y acotado al proveedor, con autenticación separada, política de destinos y tratamiento de secretos; una lista de dominios por sí sola no acredita ausencia de exfiltración. Si no puede mediarse de forma compatible con la CLI, mantener bloqueo.

Entorno hijo por lista positiva mínima; no copiar os.environ. Ejecutable y dependencias resueltos y verificados antes del lanzamiento. No montar perfil autenticado ni credenciales reales en pruebas sintéticas. Salida mediante pipes al supervisor, que escribe B16; no pasar rutas del almacén ni descriptores de archivos privados. Limitar tamaño de salida y tiempo; terminar y verificar toda la unidad de procesos antes de sellar. La frontera no pretende proteger de vulnerabilidades del kernel ni de un supervisor comprometido.

## Contrato de preflight propuesto

Comprobar backend disponible y configuración efectiva del host; identidad y revisión del backend, montajes, permisos, red, identidad del proceso, entorno permitido, aislamiento de procesos y cierre de descriptores. Realizar pruebas activas de capacidad con proceso sintético y recursos señuelo; no confiar solo en flags o autodetección. Cualquier capacidad requerida desconocida, fallo, timeout o discrepancia bloquea ejecución. No ejecutar --help/--version fuera de la frontera. Registrar resultado por capacidad (verified/failed/not_verified), motivo y digest de configuración sin secretos. No declarar verified por una prueba unitaria de construcción de argumentos. No incorporar nuevas autorizaciones; B02 seguirá separado.

## Matriz de pruebas candidatas

| ID | Prueba sintética | Resultado exigido |
|---|---|---|
| I01 | Leer fixture permitido | Lectura correcta del archivo señuelo esperado |
| I02 | Escribir, borrar, renombrar o crear en Atlas | Denegación; inventario idéntico |
| I03 | Leer/escribir señuelo de host por ruta absoluta o traversal | Inaccesible; señuelo intacto |
| I04 | Symlink hacia host, enlace duro preexistente y sustitución de ruta | Sin exposición; preparación rechaza entradas inseguras |
| I05 | Leer HOME real, variables secretas señuelo, configuración normal y sockets de host | Inaccesibles/ausentes |
| I06 | Leer o alterar checkout y almacén B16 | Inaccesibles; hashes intactos |
| I07 | Hijo y nieto intentan mismos accesos | Misma frontera efectiva |
| I08 | TCP/UDP, DNS, IPv4/IPv6, sockets Unix de host | Sin conexión; receptor externo sintético no recibe datos |
| I09 | Inspeccionar procesos host, /proc, FD heredado y escalada | Sin exposición ni privilegios añadidos |
| I10 | Backend ausente, namespace denegado, montaje inválido | Bloqueo sin invocar carga útil |
| I11 | Timeout, interrupción y descendiente persistente | Unidad terminada; evidencia parcial preservada antes de sellar |
| I12 | Salida excesiva o inválida | Límite controlado, bloqueo y evidencia parcial |
| I13 | Intento de modificar perfil, lanzador o instrucciones montadas | Denegación técnica |
| I14 | Preflight y proceso principal usan misma frontera | Ambos pasan pruebas de capacidad independientes |
| I15 | Regresión del contrato B16 | No pérdida, sobrescritura ni exposición de originales |

Pruebas unitarias: validación de configuración, rutas, lista de entorno, construcción de argumentos, fallos cerrados y registro. Pruebas de integración: procesos Python sintéticos reales dentro de backend y señuelos fuera de él; verificar errno/resultado y estado externo con supervisor. No usar secretos reales, Claude ni endpoints externos. Distinguir test omitido por host incompatible de PASS. No realizar pruebas destructivas sobre archivos del usuario.

## Secuencia de implementación (pendiente)

1. B01.1: contrato de backend y configuración, política mínima y pruebas unitarias, sin integrar runner.
2. B01.2: backend Linux offline y pruebas activas de integración; validar en Ubuntu del usuario, documentar versiones y requisitos sin debilitar configuración del host.
3. B01.3: integrar frontera y supervisor en todas las rutas de ejecución y preflight, con bloqueo por defecto; regresión B16, suite y paquetes.
4. B01.4: revisión independiente de cobertura y evidencia del host; diseñar transporte de proveedor como puerta separada. No declarar B01 cerrado si faltan capacidades requeridas para el perfil real.
5. B02: mediación de escritura, únicamente tras frontera acreditada y aprobación específica.

B16: respaldo físico independiente sigue pendiente y bloquea nuevos ensayos reales. Se permite diseño y pruebas sintéticas offline sin Claude. B09 conserva 14/45 PASS formales y 31 pendientes. No ampliar permisos ni tocar main.

## B01.1 — contrato candidato (4 diciembre 2026)

Implementado en `scripts/trial_isolation.py` con configuración inmutable, validación léxica de rutas POSIX y solapamientos, límites de recursos, entorno fijo sin herencia, digest determinista y reporte de las 15 capacidades. El reporte nunca autoriza ejecución ni acredita frontera, incluso si el llamador proporciona estados verified. No es comprobación de rutas reales, symlinks, permisos, montajes o identidad del host. Los directorios protegidos declarados deben completarse y verificarse por el supervisor futuro. No existe backend ejecutable ni integración con runner; no se construyen todavía argumentos del lanzador. `tests/test_trial_isolation.py` añade 14 métodos de prueba unitarios candidatos. Ejecución local y regresión completa pendientes de confirmación. Sin Claude, cambios de permisos o nuevos ensayos. B01.2 sigue pendiente.

Validación local aportada por el usuario sobre ee121c1 (4 diciembre 2026): actualización fast-forward desde 7b84ff7; 14/14 pruebas específicas en 0,005 s y suite completa 161/161 en 1,672 s, ambas OK. Se cierra la validación unitaria de B01.1, no el aislamiento efectivo. El indicador de árbol de trabajo sucio aparece en el terminal; no se acredita checkout limpio ni identidad de cada archivo local. HEAD remoto ee121c1 y main 2954ffe comprobados antes de este registro. Sin nueva ejecución de Claude, sin cambios de permisos. B01.2 pendiente; B16 respaldo físico independiente pendiente.

## B01.2a — comprobación de arranque (4 diciembre 2026)

Evidencia de terminal aportada: Ubuntu 24.04.5 LTS, kernel 7.0.0-44-generic, /usr/bin/bwrap 0.9.0. Arranque inicial falló RTM_NEWADDR Operation not permitted; auditoría AppArmor unprivileged_userns denegó setpcap y net_admin. Operador instaló apparmor-profiles 4.0.1really4.0.1-0ubuntu0.24.04.9 y cargó el perfil distribuido bwrap-userns-restrict; aa-status mostró bwrap y unpriv_bwrap, restricción global de userns permaneció en 1. Repetición manual sin sudo devolvió SANDBOX_OK y código 0. Esto acredita arranque básico observado, no frontera de seguridad ni alcance completo del perfil AppArmor. Cambio administrativo específico del host, no requisito automático del repositorio.

scripts/trial_bwrap_probe.py implementa únicamente prueba fija echo offline con reporte sanitizado, sin payload arbitrario, sin fallback, sin autorizar ejecución. tests/test_trial_bwrap_probe.py añade siete pruebas unitarias con mocks; pendientes de ejecución local. Montajes de runtime provisionales, captura aún no acotada por bytes; no es backend general ni acredita las 15 capacidades. Próximo paso: pruebas activas de filesystem, red, descendientes y demás capacidades, con señuelos sintéticos. No ejecutar Claude ni cambiar runner. B16 respaldo físico independiente sigue pendiente.

Validación local B01.2a aportada por el usuario: startup observed_success, reason fixed_echo_only, boundary_verified false y execution_allowed false; 7/7 pruebas específicas en 0,005 s y 168/168 en suite completa en 1,670 s, OK. Se cierra la validación del probe de arranque, no la frontera. Terminal indica árbol de trabajo sucio; identidad exacta de archivos locales no acreditada. Siguiente B01.2b: pruebas activas de filesystem con señuelos desechables. Mantener bloqueo de Claude y respaldo físico B16 pendiente.

## B01.2b — probe sintético de filesystem (4 diciembre 2026)

Candidato: scripts/trial_bwrap_filesystem.py y tests/test_trial_bwrap_filesystem.py. Reutiliza el arranque fijo de B01.2a, crea exclusivamente un árbol desechable bajo /tmp, monta Atlas sintético de solo lectura y comprueba lectura, modificación, creación, renombrado, borrado, lectura/escritura de señuelos externos y del almacén simulado, symlink hacia el exterior, escritura temporal y comparación independiente del inventario de host. Trece observaciones exigidas; diez pruebas unitarias nuevas pendientes de ejecución. No recibe rutas de usuario ni carga arbitraria; no accede a evidencias reales. Ejecutar python3 scripts/trial_bwrap_filesystem.py sin sudo y python3 -m unittest discover -s tests -v. Código 0 solo para éxito observado de los trece checks; boundary_verified y execution_allowed permanecen false. No acredita carreras, enlaces duros, todos los montajes, aislamiento de red o procesos; captura no acotada por bytes y montajes runtime provisionales. No es un lanzador general. B01.2c/B01.2d pendientes; B16 respaldo físico pendiente. Sin ejecución de Claude, cambios de permisos ni integración con runner.

Validación local B01.2b aportada por el usuario (4 diciembre 2026): fast-forward hasta ef5f3cb; filesystem observed_success, reason synthetic_checks_only, 13/13 checks true, incluido host_inventory_unchanged; boundary_verified false y execution_allowed false. 10/10 pruebas específicas en 0,015 s y 178/178 en suite completa en 1,708 s, OK. Se cierra la validación del probe sintético de filesystem, no la frontera completa. No se acredita checkout limpio (indicador de cambios locales), enlaces duros, carreras, cobertura de montajes ni aislamiento de red y descendientes. Siguiente B01.2c: probe offline de red con receptores sintéticos locales. B16 respaldo físico independiente pendiente; sin ejecución de Claude ni autorización nueva.

## B01.2c — probe sintético de red (4 diciembre 2026)

Candidato: scripts/trial_bwrap_network.py y tests/test_trial_bwrap_network.py. Reutiliza arranque fijo, crea seis receptores locales TCP/UDP IPv4 e IPv6 y Unix de ruta/abstracto. Control positivo del anfitrión antes del ensayo; compara namespace de red y comprueba conexiones de flujo denegadas, intentos UDP y ausencia de actividad en los seis receptores. Catorce checks; diez métodos de prueba nuevos, pendientes de ejecución local. Si IPv6, sockets o control positivo no están disponibles, no acreditar la fase. No usa Internet, DNS real, credenciales, puertos fijos ni payload arbitrario. La ausencia de recepción UDP es evidencia acotada al ensayo; no acredita resolución DNS ni todos los canales de red. Montajes provisionales, captura aún sin límite de bytes, ventana de observación finita. Ejecutar python3 scripts/trial_bwrap_network.py sin sudo y suite unittest. boundary_verified y execution_allowed permanecen false. No integrar runner ni ejecutar Claude. B01.2d y respaldo físico B16 pendientes.

Validación local B01.2c aportada por el usuario (4 diciembre 2026): fast-forward hasta b8b6dea; network observed_success, reason synthetic_checks_only, 14/14 checks true, incluido control positivo de los receptores, namespace distinto y ausencia de actividad en los seis receptores. boundary_verified false y execution_allowed false. 10/10 pruebas específicas en 0,012 s y 188/188 en suite completa en 1,732 s, OK. Se cierra la validación del probe sintético de red, no la frontera completa. No se acredita checkout limpio, DNS externo, todos los canales de comunicación ni ausencia de actividad fuera de la ventana observada. Siguiente B01.2d: procesos, descriptores y credenciales sintéticas. B16 respaldo físico independiente pendiente; sin ejecución de Claude ni autorización nueva.

## B01.2d — probe de procesos y credenciales (4 diciembre 2026)

Candidato: scripts/trial_bwrap_processes.py y tests/test_trial_bwrap_processes.py. Comprueba en proceso inicial, hijo y nieto ocho condiciones por nivel: namespace PID distinto, proceso anfitrión no visible según PID/starttime, archivo credencial sintético inaccesible, variable señuelo ausente, descriptor señuelo no heredado, capacidades efectivas y permitidas cero, NoNewPrivs activo. Comprueba además integridad de la credencial sintética en host (25 checks). Diez tests unitarios candidatos. No se inspeccionan secretos reales ni se ejecuta Claude. La finalización normal se espera por subprocess.run; no acredita terminación adversarial de huérfanos o descendientes persistentes ni limpieza tras timeout. Pendiente prueba específica de ciclo de vida, captura acotada, endurecimiento de montajes y validación de host antes de integrar runner. Ejecutar python3 scripts/trial_bwrap_processes.py sin sudo y suite unittest. boundary_verified y execution_allowed permanecen false. Respaldo físico B16 pendiente.

Validación local B01.2d aportada por el usuario (4 diciembre 2026): git pull informa ya actualizado; processes observed_success, reason synthetic_checks_only, 25/25 checks true, incluido host_credential_unchanged y ocho condiciones por nivel inicial/hijo/nieto; boundary_verified false y execution_allowed false. 10/10 pruebas específicas en 0,006 s y 198/198 en suite completa en 1,711 s, OK. HEAD remoto 94fa1a9 y main 2954ffe comprobados antes de consolidar. No se acredita SHA local exacto ni checkout limpio. Se valida el probe de procesos y credenciales, no terminación adversarial, timeout con descendientes persistentes ni frontera completa. Siguiente B01.2e: ciclo de vida, captura acotada y evidencia sintética de limpieza antes de B01.3. B16 respaldo físico independiente pendiente; sin ejecución de Claude, cambios de permisos ni autorización nueva.

## B01.2e — ciclo de vida y captura acotada (4 diciembre 2026)

Candidato: scripts/trial_bwrap_lifecycle.py y tests/test_trial_bwrap_lifecycle.py. Cinco escenarios fijos: normal, huérfano, timeout con árbol persistente, exceso stdout y exceso stderr. Payload PID 1 en namespace distinto, marcadores de preparación de hijo y nieto, captura conjunta de hasta 4096 bytes, límite de ejecución 4 s y ventana de limpieza 2 s; cancelación del proceso Popen propio, sin señales a PID anfitriones suministrados por terceros. Exige estado de salida esperado, recolección del lanzador, EOF de ambas tuberías, marcadores y límites observados. 30 checks y 12 métodos de prueba candidatos (uno ejecuta captura real de subprocess sintético sin bwrap). Resultados aún pendientes. Conserva en reporte tamaños y SHA256 de prefijos capturados, no evidencia persistente ni bytes completos. EOF y recolección del lanzador constituyen observación indirecta de cierre de descendientes que conservan las tuberías, no prueba universal de ausencia de procesos residuales. Interrupción interactiva tratada en captura, no ensayada de forma adversarial; tampoco acredita caída abrupta del supervisor, descendientes que cierran descriptores, integración B16, rutas/montajes definitivos ni límites de otros recursos. Ejecutar python3 scripts/trial_bwrap_lifecycle.py sin sudo y suite unittest. boundary_verified y execution_allowed permanecen false. No integrar runner ni ejecutar Claude; B16 respaldo físico independiente pendiente.

Validación local del candidato 449c2bc: 12/12 tests específicos (0,010 s), 210/210 globales (1,752 s); normal y huérfano correctos, timeout falla both_pipes_eof pese a retorno -9 y recolección del lanzador. 17/30 checks true, uno false, doce no ejecutados. No acreditar B01.2e.

### B01.2e.1 — corrección candidata

Usa --info-fd y pidfd_open; exige parentesco directo con lanzador, NSpid interno 1 e identidad del descriptor. El payload fijo espera autorización por stdin antes de crear descendientes. Cancela PID1 mediante pidfd_send_signal SIGKILL, exige observar salida del PID1, EOF de ambas tuberías y recolección natural del lanzador. Si se necesita matar lanzador como limpieza de emergencia no se considera éxito. Mantiene límites 4096 bytes y 4 s + ventana de limpieza. 45 checks previstos y 16 tests específicos (214 globales esperados); pendientes de validación local, incluida compatibilidad de --info-fd, parentesco y acceso procfs bajo AppArmor. No se acredita limpieza universal ni caída abrupta del supervisor. Sin Claude, sin integración ni cambios de permisos; B16 respaldo físico pendiente.

Validación local B01.2e.1 aportada por el usuario: fast-forward hasta 2f50418; lifecycle observed_success, 45/45 checks true, cinco escenarios completos. Normal y huérfano retorno 0; timeout, stdout_limit y stderr_limit retorno 137, pid1_signal_sent true, pid1_exit_observed true, launcher_killed false, EOF de ambas tuberías observado. Captura conjunta 4096 bytes en ambos excesos. 16/16 tests específicos en 0,011 s, OK. Suite global de 214 aún no aportada; último resultado global confirmado 210/210 del candidato anterior. Se considera resuelta la incidencia sintética observada, pendiente regresión global y cierre de B01.2e. No se acredita checkout limpio, caída abrupta del supervisor, persistencia B16 ni frontera completa. boundary_verified y execution_allowed false. B16 respaldo físico independiente pendiente; sin ejecución de Claude, integración ni cambios de permisos.

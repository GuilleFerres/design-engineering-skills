# B16 — almacén privado de evidencias

## Contrato de almacenamiento

`prepare` y `run` imprimen primero `Ensayo: RUTA`, la ruta persistente que recibe `trial_analysis.py`, y después `Workspace temporal: RUTA`, la copia desechable de Atlas. No buscar el último directorio de `/tmp`. El workspace contiene Atlas y, si procede, el perfil de prueba nuevo; su directorio evidence vacío solo conserva el layout requerido por los adaptadores. Los originales se escriben directamente en el almacén, no se trasladan al terminar. No se copia el perfil ni se borra automáticamente el workspace. El prompt, paquetes y contexto de instrucciones conservan sus contratos. Los flags, permisos del agente y supervisor permanecen intactos.

Ruta predeterminada: `~/.local/share/design-engineering-skills/trials`. Precedencia: `--storage-dir RUTA` > `DES_TRIAL_STORAGE_DIR` > ruta predeterminada. POSIX y filesystem con flock, enlaces duros y fsync de archivos/directorios. No usar ubicaciones temporales, sincronizadas públicamente o dentro del checkout/configuración de Claude. El CLI rechaza raíces temporales conocidas, HOME y solapamientos con repositorio/perfiles protegidos; no puede comprobar la durabilidad de cada montaje. Directorios nuevos 0700, archivos de evidencia/checkpoints nuevos 0600. Se rechazan destinos existentes inseguros, enlaces simbólicos en rutas de almacenamiento, evidencias no regulares y enlaces duros en los originales. No se cambian permisos de copias históricas: archivos regulares del usuario no escribibles por grupo/otros pueden conservar sus modos históricos dentro de un directorio de ensayo privado.

    python3 scripts/claude_trials.py prepare --case UI-REVIEW-POS
    python3 scripts/claude_trials.py prepare --case UI-REVIEW-POS --storage-dir /ruta/privada/persistente

Prepare no invoca Claude. Usa el checkout Git real con el commit congelado del fixture disponible. La ruta impresa sirve también para ejecutar el análisis tras eliminar Atlas, si existen los archivos necesarios para el análisis. Run crea un ensayo nuevo, no reutiliza prepare. No ejecutar agentes hasta acreditar aislamiento y autorización conforme a la guía general.

## Inventario, sellado y comprobación

    python3 scripts/trial_storage.py inventory
    python3 scripts/trial_storage.py verify /ruta/des-trial-XXX
    python3 scripts/trial_storage.py seal /ruta/des-trial-XXX

`inventory` enumera las entradas des-trial-* de la raíz, identidad/revisiones disponibles, estado de ejecución declarado, etapa, archivos ausentes, tamaño y SHA-256, sin imprimir contenido de logs. `verify` comprueba hashes registrados y coherencia de la traza con analysis.json cuando existe; código 0 solo para integridad verified. `legacy` indica que no hay cadena de inventario, `unsealed` que hay datos sin checkpoint, `unavailable` en inventario indica que no se pudo comprobar el ensayo (incluye lock ocupado). Un inventario no equivale a aceptación ni a ausencia de pérdidas; inspeccionar cada estado.

Cada ensayo nuevo tiene `storage/lock` y checkpoints JSON numerados e inmutables con identidad, etapa, inventario completo de evidence/ y SHA-256 del checkpoint previo. Se publica cada checkpoint con creación exclusiva y sincronización; un fichero previamente sellado no se modifica ni se acepta con un digest nuevo. Se sellan asignación, preparación, ejecución final o error y análisis offline nuevo. Si falla preflight/preparación, se conservan los archivos realmente escritos y se registra incomplete si es posible, sin inventar execution.json, results.json ni métricas. Si el proceso muere antes del último checkpoint, los archivos recibidos siguen en el almacén; el estado no sellado exige revisión. Los archivos no escritos o bytes no sincronizados antes de un fallo abrupto pueden perderse. Un archivo JSON parcial o una traza contradictoria puede impedir sellado y análisis; conservar los bytes y diagnosticar, no regenerar los originales.

`seal` añade un checkpoint de los archivos presentes tras verificar los anteriores, incluso para una copia histórica privada que ya esté en el almacén. Una repetición sin cambios no escribe otro checkpoint. Solo repara el enlace de staging propio que pudiera quedar tras publicación atómica, no elimina originales. Los checkpoints no autentican por sí mismos la procedencia histórica ni prueban completitud. Antes de sellar o recuperar, comprobar que todos los escritores y procesos hijos terminaron; flock es cooperativo y no garantiza que un hijo huérfano haya dejado de escribir. No sellar una traza activa. No editar archivos sellados. El analizador mantiene el formato v1 de analysis.json y results.review.json, acepta directorios históricos sin storage/ y, para ensayos gestionados, exige integridad verified antes de analizar y sella las salidas nuevas. Los modos --activity-only y --resources-only no escriben. Tras una revisión humana, crear results.final.json de forma exclusiva y ejecutar seal para añadirlo; el evaluador conserva su interfaz y no se cambia.

## Recuperación y copia independiente

    python3 scripts/trial_storage.py recover /ruta/historica/des-trial-XXX
    python3 scripts/trial_storage.py --storage-dir /ruta/backup/privado recover /ruta/origen/des-trial-XXX
    python3 scripts/trial_storage.py verify /ruta/backup/privado/des-trial-XXX

`recover` copia exclusivamente evidence/ y, cuando existe, su cadena de checkpoints, nunca atlas/, config/, credenciales del perfil ni entorno. Mantiene el identificador de ensayo; rechaza colisiones incluso si los bytes coinciden, no sobrescribe ni borra el origen. Comprueba los bytes de origen y destino, y añade checkpoint con procedencia legacy o cadena verificada. Si la copia se interrumpe, el destino parcial se conserva sin pretender ser una copia completa; examinarlo con inventory/verify, conservarlo aparte antes de intentar una nueva recuperación en raíz vacía. No simular trazas ausentes. Para restaurar un backup, usar recover con otra raíz vacía. La copia debe estar en almacenamiento independiente elegido por el operador; verificarla y conservar por separado el digest de cabecera reportado. Los hashes no sustituyen un backup ni una firma externa. No publicar estos archivos en GitHub ni compartir registros sin sanitización.

Para los nueve ensayos copiados antes de B16 se completó el inventario, cotejo con FIRST-PASS.md, sellado, verificación y recuperación en segundo almacén local. No reimportar sobre sí mismos. Falta verificar copia privada en dispositivo físico independiente antes de nuevos ensayos. Conservar sus 14/45 PASS formales documentados y los 31 pendientes; los 36 originales no disponibles no se recuperan por instalar este código.

## Límites de seguridad y validación

El almacenamiento protege contra sobrescritura accidental, colisiones y alteraciones detectables de bytes registrados; no es una frontera contra procesos hostiles del mismo UID, sustitución concurrente maliciosa de rutas, eliminación de toda la cadena o de su último checkpoint sin ancla independiente, ni pérdida del soporte físico. No prueba ausencia de efectos externos. Linux/macOS requieren validar filesystem y permisos en el entorno real; pruebas sintéticas no acreditan aislamiento del agente, operación real de Claude ni comportamiento con escritura. Si un fallo de disco impide publicar un checkpoint, detener nuevos ensayos y preservar los archivos restantes. B01/B02 continúan pendientes.

## Validación operativa (3 diciembre 2026)

Implementación 5454e7e108c9773372b62e556d639df7e08f854d. 147/147 pruebas en 2,239 s con umask habitual 002 tras corregir permisos de fixture legacy. Nueve originales de 13 archivos cada uno sellados/verificados; nueve copias recuperadas/verificadas con los mismos inventarios SHA-256 y bytes. Esta prueba de recuperación entre raíces locales no acredita supervivencia a fallo físico del disco. Respaldo físico independiente pendiente; mantener bloqueo de nuevos ensayos. [Registro](STATUS.md).

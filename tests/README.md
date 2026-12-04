# Pruebas de distribución

Ejecutar desde el checkout completo con Python 3.10+:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/skills.py validate
python3 scripts/skills.py build
```

La suite usa unittest y directorios temporales; no escribe en HOME ni en proyectos reales, no instala paquetes, no accede a la red y no requiere agentes.

Cobertura: catálogo, metadatos, JSON con claves duplicadas, recursos ausentes, enlaces internos/transitivos y ejemplos de código, escapes, colisiones y symlinks, ZIP autónomos/reproducibles, protección de dist, instalación y actualización, dry-run, instalaciones no gestionadas, cambios manuales y reversión ante un fallo simulado.

La prueba RepositoryTests.test_catalog_and_all_packages verifica el catálogo real de 14 skills, contenido de 15 ZIP y su instalación en un destino temporal. En fase 7 se ejecutaron 13 pruebas de fixtures con éxito; la prueba integral no se ejecutó por falta de checkout completo en el entorno de ejecución. Se probaron adicionalmente las cuatro skills reales disponibles de fase 3 (build repetido e instalación aislada en ambas rutas). Se comprobaron nombres, manifiestos y enlaces directos de las 14 en el repositorio remoto. Posteriormente, el usuario ejecutó la suite completa en su checkout de alpha.7: 14/14 pruebas en 0,143 s y generación de 15 ZIP. Evidencia: salida de terminal aportada en conversación. La suite de alpha.8 debe ejecutarse de nuevo.

El comando validate --claude-app verifica el límite de descripción; no prueba activación. En alpha.8 se añade test_acceptance.py (lógica de evaluación y catálogo de casos), el CLI scripts/acceptance.py y [protocolo de aceptación](acceptance/README.md). La ejecución real, importación y medición de contexto siguen pendientes.

En fase 8 se ejecutaron 25 pruebas de fixtures (13 de distribución y 12 del evaluador) con éxito, en 0,038 s. Se verificaron los hashes del código ejecutado frente al árbol preparado. Las dos pruebas integrales del catálogo real no se ejecutaron en ese entorno (sin acceso de clonación). Ejecutar las 27 pruebas sobre el checkout actualizado; véase [estado](acceptance/STATUS.md).

Resultado posterior aportado por el usuario: 27/27 pruebas en 0,185 s; validate --claude-app correcto, 15 ZIP y 43 casos válidos. El laboratorio de aceptación está en [fixtures/enterprise-lab](../fixtures/enterprise-lab/README.md); su validación frontend queda pendiente.

Fase 8.3: test_claude_trials.py añade ocho pruebas de extracción, aislamiento lógico, flags, captura y borradores. Ejecutar unittest discover -s tests -v (35 pruebas previstas). No inicia Claude ni consume tokens. Véase [guía](acceptance/CLAUDE-CODE.md).

Compatibilidad 2.1.333: ejecución local anterior aportada por el usuario, 35/35 en 0,184 s y preparación de dos ensayos correcta. Se añaden ocho pruebas de fallback, preflight y configuración dedicada; ejecutar suite completa (43 previstas). No consumen tokens ni invocan Claude.

Analizador offline: test_trial_analysis.py añade 15 pruebas de correlación, trazas parciales, métricas, aislamiento y borradores sin calificación. Suite completa prevista: 58. Las 43 anteriores pasaron en el equipo del usuario en 0,203 s. Ejecutar python3 -m unittest discover -s tests -v y python3 scripts/trial_analysis.py /ruta/des-trial-XXX. No inicia agentes.

Resultado local confirmado por el usuario (commit 5d020aa): 58/58 pruebas en 0,196 s, OK. Análisis offline de UI-REVIEW-POS completado sin incidencias y borrador aceptado estructuralmente por acceptance.py, con evaluación cualitativa todavía no verificada. Véase [estado](acceptance/STATUS.md).

Regresión de configuración reutilizada: diez pruebas adicionales de almacenamiento integrado, JSON inválido/duplicado, rutas desconocidas, symlinks, tamaño y conservación de restricciones. Suite prevista: 68; las 58 anteriores se validaron localmente. Ejecutar unittest discover -s tests -v antes del siguiente piloto.

Regresión del almacenamiento integrado: 68/68 pruebas en 0,200 s, OK, según salida local aportada por el usuario sobre ea963f1. Segundo piloto ejecutado y analizado correctamente; revisión formal pendiente. Véase [estado](acceptance/STATUS.md).

Regresión de aprobación de tokens: dos pruebas unitarias adicionales, suite prevista de 70; matriz ampliada a 45 casos (43 anteriores intactos). Verifican contratos de nuevos escenarios y que un fallo cualitativo produce fail incluso sin escritura observada. No sustituyen ensayos reales. Validación local pendiente.

Validación local de la regresión de tokens (9db3ec8): 70/70 tests en 0,351 s, 14 skills válidas, 45 escenarios estructuralmente válidos y 15 ZIP generados. FAIL histórico confirmado por evaluador. Repetición real del caso original con revisión favorable, confirmación formal pendiente. Véase [estado](acceptance/STATUS.md).

Actividad de herramientas: ocho pruebas nuevas (78 previstas), distinguen inventario inicial, llamadas fuera del inventario y perfil, intentos directos con error/resultado desconocido/devuelto, cambios persistentes sin atribución, inventario/delta faltantes y herramientas indirectas. Validación local pendiente. --activity-only permite revisar trazas históricas sin modificar evidencias.

Evidencia local sobre 215a37e: 78/78 pruebas en 0,254 s, 14 skills válidas, 45 casos, 15 ZIP sin cambios. --activity-only identificó dos Edit con error fuera del inventario y perfil en cada uno de los dos ensayos reales, sin cambios persistentes. Se añaden diez pruebas de integración declarativa (88 previstas), sin llamadas al agente. Validación local pendiente.

Validación local de 0aaf5f6: 88/88 en 0,279 s, 14 skills, 45 casos y 15 ZIP sin cambios; prepare con política y coincidencia SHA-256 confirmados. Dos pruebas estáticas de regresión de enrutamiento añadidas (90 previstas). Comprueban disparadores en metadatos y que política favorable no exime de selección automática. No prueban activación del modelo. Véase [estado](acceptance/STATUS.md).

Evidencia local b404047: 90/90 en 0,365 s, 14 skills, 45 casos, 15 ZIP generados. Diez pruebas nuevas de composición/enrutamiento y evidencia (100 previstas): cuatro configuraciones, hashes, destinos existentes/simbólicos, alteraciones, contexto separado, conservación de prompt/paquetes y ausencia de activación inferida. Ejecución local pendiente.

Validación local 5cc1407: 100/100 en 0,365 s, 14 skills, 45 casos, 15 ZIP sin cambios; composición y hash confirmados. Siete ensayos de configuración E registrados en [STATUS](acceptance/STATUS.md). Incidencia de turnos y plan de investigación en [TURN-LIMIT](acceptance/TURN-LIMIT.md); sin pruebas nuevas ni cambio de código en este registro.

Control de recursos: 15 pruebas nuevas previstas (115 total), con contadores puros, runner simulado y procesos Python sintéticos POSIX; sin modelo ni red. Validación local pendiente. Incluyen umbral paralelo, duplicados, formato inválido, timeout sin salida y después de EOF, stderr, conservación de bytes y bloqueo estricto.

Validación local a119710: 115/115 en 1,845 s, 14 skills, 45 casos, 15 ZIP sin cambios, diagnóstico NEG exceeded y tres controles reales favorables. Ocho nuevas pruebas estáticas de routing completo (123 previstas): cobertura exacta, exclusiones, tamaño, independencia de casos, límites, fronteras, composición y no incrustación de procedimientos. No prueban activación real. Validación local pendiente.

Validación local de routing completo (760caf3): 123/123 pruebas en 1,325 s, OK; 14 skills, 45 casos, 15 ZIP sin cambios. [Primera pasada](acceptance/FIRST-PASS.md) separa 45 ejecuciones de aceptación formal (cinco PASS aportados, 40 pendientes). No se repite suite en el registro documental.

B16: 24 pruebas nuevas en test_trial_storage.py, 147/147 superadas en entorno de revisión con Python 3.13.5 del sistema, sin invocar Claude. Incluyen persistencia tras borrar workspace, ejecuciones simuladas normales/bloqueadas/interrumpidas, permisos, colisiones, locks, rutas inseguras, hashes, archivo alterado/ausente, interrupción de publicación/copia, recuperación y análisis histórico. La suite base 123/123 pasa con ese intérprete; el intérprete por defecto del entorno de revisión falla ya antes de B16 en un timeout de proceso auxiliar de 500 ms. No se cambia test ni supervisor. Validación operativa en equipo del usuario: 145/147 con umask 002 (dos errores de permisos de fixture legacy), 147/147 en 1,954 s con umask 077; tras establecer mkdir(mode=0o700) en el helper legacy, 147/147 en 2,239 s con umask habitual. No se relajan controles. Nueve originales sellados y nueve copias verificadas en segundo almacén local; respaldo físico independiente pendiente. [Guía](acceptance/STORAGE.md).

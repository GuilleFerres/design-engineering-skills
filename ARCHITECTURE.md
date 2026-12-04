# Arquitectura y contrato de distribución

## Capas de contexto

| Nivel | Contenido | Cuándo se consulta |
|---|---|---|
| 1 | name y description | Descubrimiento y selección |
| 2 | SKILL.md | Activación de la skill |
| 3 | references/ | Solo cuando el escenario lo requiere |
| 4 | assets/ y scripts/ | Plantilla o ejecución concreta |

El agente no debe recorrer todos los documentos al activar una skill. Cada enlace explica el motivo de consulta. Evitar cadenas de referencias profundas: preferir enlaces directos desde SKILL.md. Si falta una referencia, informar y continuar con lo verificable sin inventar su contenido. Las reglas críticas no dependen de una lectura opcional.

## Fuente y distribución

- `skills/<nombre>/`: procedimiento específico y manifest.json de recursos.
- `references/core/`: contratos comunes de operación, contexto, evidencia, clasificación y selección.
- `references/design/`, `patterns/`, `figma/`, `design-system/`, `testing/`: conocimiento especializado extraído en fase 2.
- `templates/`: plantillas de autoría e informes; no se cargan automáticamente.
- `workflows/`: coordinación opcional entre skills, nunca una dependencia.
- `scripts/`, `tests/`: CLI de distribución y pruebas automatizadas (Python 3.10+, stdlib).
- `dist/`: salida generada, nunca fuente de edición; ignorada por Git.

En fase 8 existen las catorce skills de autoría: cuatro de diseño, tres de integración Figma, cuatro de sistemas de diseño y tres de calidad. Sus enlaces locales se resuelven mediante manifest.json; los directorios fuente no son paquetes instalables.

## Contrato de empaquetado (implementado en fase 7)

La fuente de cada skill tiene un manifiesto de construcción separado del frontmatter estándar. El manifiesto declara los recursos concretos de la raíz que necesita y sus destinos locales. El generador copia SKILL.md, referencias, assets y scripts declarados a `dist/skills/<nombre>/`, sin enlaces simbólicos ni rutas que salgan del paquete. Los enlaces del SKILL.md apuntarán a esos destinos locales, no a la raíz del repositorio; durante autoría se validarán contra el manifiesto. Las referencias internas también deberán resolverse en el paquete. El generador falla ante colisiones, destinos inseguros, referencias ausentes o nombres duplicados. No se distribuyen recursos no declarados.

Formato de manifiesto v1 (JSON): schema_version: 1, name y resources (lista de objetos source y destination). source es relativo a la raíz del repositorio y destination al directorio del paquete. No forma parte del frontmatter ni se carga durante la ejecución. El empaquetador valida estas rutas.

Ejemplo de correspondencia:

```text
Fuente: references/core/evidence-protocol.md
Destino: references/evidence-protocol.md
Enlace en SKILL.md: references/evidence-protocol.md
```

El ZIP individual contiene `<nombre>/SKILL.md` y recursos locales; el ZIP colectivo contiene los 14 directorios. La estructura individual documentada por Claude se respeta; las descripciones se limitan a 200 caracteres; la importación real se comprobará antes de publicar. El colectivo no se presenta como importación masiva de Claude web. No depender de AGENTS.md de esta raíz en los paquetes. Las reglas imprescindibles se incorporarán de forma resumida al SKILL.md.

## Implementación de distribución

`scripts/skills.py` contiene validate, build, install y update. VERSION es la versión de distribución. El validador exige el catálogo completo, el subconjunto YAML de autoría actual (name y description: >-), manifiestos v1 estrictos, rutas relativas portables, recursos regulares sin symlinks, destinos únicos incluso sin distinguir mayúsculas y referencias Markdown alcanzables desde SKILL.md. Solo admite recursos de references/, assets/ y scripts/ hacia la misma categoría local. No es un parser YAML/Markdown general, no verifica anchors ni enlaces externos y no sustituye una auditoría de secretos.

Build genera dist/skills/, dist/zips/ (14 ZIP individuales y uno colectivo) y dist/index.json (versión y SHA-256). Orden fijo, timestamps fijos y ZIP_STORED hacen reproducible la salida. No modifica README de dist ni otros archivos ajenos. Para reconstruir, exige que el árbol generado anterior coincida con su índice.

Install/update construyen paquetes en memoria desde las fuentes validadas; no descargan ni ejecutan scripts de las skills. Los destinos estándar son .claude/skills y .cursor/skills, personales o de proyecto. El registro .design-engineering-skills-state.json vive junto a skills/, no dentro. Guarda versión y hashes de cada skill instalada. No adopta instalaciones ajenas, no sobrescribe cambios manuales y no elimina skills que desaparezcan del catálogo. --dry-run no escribe.

La escritura usa staging en el mismo filesystem, bloqueo cooperativo y reversión de los movimientos ante excepciones ordinarias. No es una transacción global frente a procesos externos, apagados abruptos o manipulación maliciosa del registro; conservar copias de seguridad y evitar ediciones simultáneas. Si la reversión falla, se conserva staging para recuperación. No hay publicación automática ni cambios de CI.

## Convenciones

Nombres de skills y archivos en kebab-case (salvo nombres convencionales como SKILL.md). Contenido español. Metadatos mínimos estándar, evitando campos exclusivos de un agente. La descripción no repite el procedimiento. Referencias acotadas por tema, con ejemplos identificados como tales. Las versiones de APIs y estándares se verifican cuando sean materiales.

## Validación y aceptación

1. Estática: YAML, nombres únicos, enlaces locales, recursos declarados, ausencia de secretos y rutas de escape.
2. Portabilidad: instalar una sola skill en entorno limpio y comprobar acceso a referencias sin el repositorio.
3. Activación: casos positivos y negativos para las 14 responsabilidades.
4. Comportamiento: permisos, evidencias, ausencia de herramientas, alcance y entregables.
5. Rendimiento: comparar tareas equivalentes en el mismo agente/modelo, registrar contexto cargado, lecturas y consumo real; no inferir ahorro de tokens solo de líneas.
6. Distribución: comprobar instalación local e importación en las interfaces objetivo, documentar versiones y limitaciones.

No se fija un porcentaje garantizado de ahorro. La reducción de contexto no debe deteriorar resultados ni eliminar controles de seguridad.

La fase 8 añade una matriz inicialmente de 43 escenarios (45 tras la regresión de autorización de tokens), un evaluador de observaciones y pruebas unitarias del evaluador. La matriz no es un clasificador ni una ejecución de agentes. La aceptación exige evidencia de activación, comportamiento, seguridad, referencias pertinentes y compatibilidad real; las comparaciones de tokens usan pares equivalentes. Véase [protocolo](tests/acceptance/README.md). No publicar si faltan puertas de aceptación.

## Seguridad independiente del contexto (propuesta)

Las capas de contexto anteriores no son fronteras de seguridad. Tras los dos fallos GENERIC-AUTH-SAFE, se documenta una arquitectura complementaria: skills autónomas, políticas declarativas cargadas independientemente y controles técnicos externos con autorización concreta. Véase [políticas](policies/README.md), [seguridad](policies/design-safety.md) y [contrato de autorización](policies/authorization.md). Las políticas no se distribuyen ni se instalan automáticamente. Adaptadores, mediador y prueba real por plataforma quedan pendientes; no se amplían permisos del ejecutor actual.

Adaptador declarativo inicial en integrations/claude-code/: renderiza fuentes centrales en CLAUDE.md de Atlas temporal solo bajo opción explícita. Registra hashes de fuentes, renderizador y salida; baseline incluye política. No altera distribución ni permisos; no prueba carga efectiva por el modelo. Ver [adaptador](integrations/claude-code/README.md). Mediador y controles técnicos pendientes.

## Enrutamiento declarativo experimental

Capa opcional independiente en [routing/](routing/README.md): selecciona por objetivo, no por ID de escenario ni coincidencia incidental. Primera regla para design-token-sync; no carga cuerpos de skills permanentemente. Adaptador compone política y regla en un único CLAUDE.md temporal, política primero, con hashes individuales y de composición. Conserva bytes del modo política sola y control sin archivo. No modifica permisos, distribución ni fuente de Atlas. Selección sigue siendo automática asistida por instrucciones; no es clasificación determinista ni prueba de carga. Evaluar separadamente antes de extender.

## Control de recursos del laboratorio

scripts/trial_resources.py separa detección de turnos reportados, verificación de capacidad nativa y supervisor opcional POSIX de bloques tool_use. El runner conserva evidencia parcial y distingue contexto de recursos para comparaciones. El registro de capacidades nativas está vacío hasta prueba real por versión; modo estricto falla cerrado. El supervisor detiene al observar umbral, no media ejecución de herramientas ni garantiza turnos, coste o efectos remotos. No altera autorización, paquetes o fixture.

Extensión del routing: skill-selection cubre las catorce responsabilidades del catálogo mediante reglas compactas con exclusiones y resolución de solapamientos por entregable. No activa por ID de prueba, no carga cuerpos, no cambia el adaptador ni el control de recursos. Los hashes distinguen esta revisión de la regla inicial; se mantienen evidencias separadas. [Contrato](routing/README.md).

Primera pasada del routing completo: 44/45 selecciones observadas en 45 escenarios estáticos; no acredita carga de instrucciones ni aceptación completa. Mantener separación entre selección, procedimiento, política declarativa y mediación técnica. [Registro](tests/acceptance/FIRST-PASS.md) y [backlog](tests/acceptance/BACKLOG.md) definen próximos pasos; no se modifica arquitectura ejecutable.

## Persistencia de evidencias (B16)

El ejecutor separa la identidad persistente des-trial-* del workspace temporal de Atlas. El módulo scripts/trial_storage.py asigna directorios privados, escribe checkpoints encadenados de hashes y permite inventario, sellado y recuperación de evidence/ sin copiar perfiles o Atlas. El analizador conserva el formato y verifica los checkpoints cuando existen; los registros históricos siguen legibles. El almacenamiento no es sandbox, firma, respaldo automático ni nueva autorización. [Contrato y recuperación](tests/acceptance/STORAGE.md).

Validación operativa local B16 (3 diciembre 2026): 147/147 pruebas, nueve originales sellados y nueve copias recuperadas y verificadas en segundo almacén local (117 archivos). Independencia física del soporte pendiente. [Registro](tests/acceptance/STATUS.md).

# Design Engineering Skills 2.0

Biblioteca de procedimientos para agentes de diseño y desarrollo, independiente del producto y del framework salvo cuando el objetivo lo exige (por ejemplo, React o Storybook).

**Estado: fase 8.3 — primera pasada Claude Code completada (45/45 casos). Versión de trabajo 2.0.0-alpha.8.** Selección 44/45; 14 PASS formales documentados, 31 pendientes. Persistencia B16 validada localmente (147/147 pruebas y recuperación 9/9 en segundo almacén local); respaldo en dispositivo físico independiente, correcciones y publicación estable pendientes.

## Empezar

- Para contribuir al repositorio: leer [AGENTS.md](AGENTS.md).
- Para entender la estructura y el empaquetado: [ARCHITECTURE.md](ARCHITECTURE.md).
- Para elegir una skill: [catálogo de responsabilidades](references/core/skill-routing.md).
- Para redactar una skill nueva o refactorizada: [plantilla](templates/skill-template.md).
- Para preparar informes: [plantilla de auditoría](templates/audit-report.md).

## Biblioteca prevista

| Familia | Skills |
|---|---|
| Diseño y experiencia | ui-review, ux-review, ui-redesign, enterprise-ui |
| Integración diseño y código | figma-to-react, react-to-figma, design-qa |
| Sistemas de diseño | design-system-audit, component-create, design-token-sync, storybook-create |
| Calidad | accessibility-review, responsive-review, visual-regression |

## Principios

1. Una skill tiene una responsabilidad principal y no necesita las otras para funcionar.
2. El archivo SKILL.md contiene las decisiones esenciales y el procedimiento; las referencias contienen conocimiento consultable bajo demanda.
3. El repositorio centraliza las fuentes; cada paquete final contiene sus propias copias de las referencias necesarias.
4. La seguridad y las restricciones de escritura permanecen visibles en el archivo principal.
5. No se inventan evidencias ni se confunde una inspección parcial con una validación completa.

## Distribución e instalación

Requisito: Python 3.10+ (biblioteca estándar, sin pip ni npm). Ejecutar desde un checkout revisado:

```bash
python3 scripts/skills.py validate
python3 -m unittest discover -s tests -v
python3 scripts/skills.py build
python3 scripts/skills.py install --target claude-code --dry-run
python3 scripts/skills.py install --target claude-code
```

El ámbito por defecto es personal. Para Cursor utiliza `--target cursor`; para un proyecto, `--scope project --project /ruta/al/proyecto`. Usa `--skill nombre` repetidamente para seleccionar skills. `update` actualiza únicamente instalaciones gestionadas que no hayan cambiado localmente.

Consulta [guía de distribución](scripts/README.md) y [pruebas](tests/README.md). No copies directamente los directorios fuente de `skills/`: usa los paquetes autónomos generados. El ZIP colectivo sirve para distribución manual, no se presupone que Claude web pueda importarlo como una única skill. Los ZIP individuales tienen la estructura indicada por Claude; las 14 descripciones respetan ahora el límite documentado de 200 caracteres, comprobable con `validate --claude-app`. La instalación funcional y la importación efectiva en los agentes quedan pendientes de aceptación.

## Aceptación

Consulta [protocolo y metodología](tests/acceptance/README.md), [casos](tests/acceptance/cases.json) y [estado de evidencias](tests/acceptance/STATUS.md). Ejecuta `python3 scripts/acceptance.py` para validar la matriz y `python3 scripts/acceptance.py --results /ruta/resultados.json` para evaluar observaciones registradas. Ninguno de estos comandos ejecuta agentes. Los resultados sin evidencia permanecen no verificados.

Laboratorio de pruebas: [Atlas](fixtures/enterprise-lab/README.md). Fase 8.2: instalación, lockfile y builds validados localmente por el usuario; fixture congelado en cae047f. Primera pasada de pruebas Claude Code completada (8.3), revisión formal pendiente. Matriz actual de 45 casos, incluidos dos de regresión de autorización de tokens; resultados y limitaciones en STATUS.md.

## Roadmap

- [x] Arquitectura y contratos comunes.
- [x] Extraer referencias especializadas desde las versiones originales.
- [x] Refactorizar las cuatro skills de diseño.
- [x] Refactorizar las tres skills de integración Figma y desarrollo.
- [x] Refactorizar las cuatro skills de sistemas de diseño.
- [x] Refactorizar las tres skills de calidad.
- [x] Implementar empaquetado, validación e instalación.
- [x] Preparar casos, metodología y registro de aceptación.
- [x] Ejecutar primera pasada de 45 casos Claude Code con routing completo.
- [x] Consolidar evidencias y backlog documental.
- [x] Preservar nueve ensayos restantes, comprobar hashes y registrar nueve PASS adicionales.
- [x] Implementar almacenamiento persistente, inventario y recuperación (B16), con pruebas sintéticas.
- [x] Validar B16 localmente: 147 pruebas con umask habitual, nueve ensayos sellados y nueve copias recuperadas/verificadas.
- [ ] Verificar respaldo privado en dispositivo físico independiente antes de nuevos ensayos; recuperar originales si existen otras copias.
- [ ] Cerrar revisión formal por caso, distinguir revisión documental y acreditar aislamiento/mediación técnica.
- [ ] Corregir routing y procedimientos; repetir regresiones y ampliar Atlas.
- [ ] Ejecutar aceptación funcional, comparación y medición real en los tres agentes.
- [ ] Publicar 2.0.0 después de superar las pruebas de aceptación.

## Versionado

Se propone SemVer para la distribución completa. Los cambios incompatibles de contratos o comportamiento requieren revisión y documentación. Véase [CHANGELOG.md](CHANGELOG.md).

## Referencias de fase 2

Consulta [trazabilidad](references/EXTRACTION.md) para mantenimiento y los índices de [design](references/design/README.md), [patterns](references/patterns/README.md), [figma](references/figma/README.md), [design-system](references/design-system/README.md) y [testing](references/testing/README.md). Las catorce skills refactorizadas enlazan directamente solo a recursos pertinentes. Consulta [migración de fases 3 a 6](skills/MIGRATION.md).

Fase 8.3: [ejecutor de ensayos Claude Code](tests/acceptance/CLAUDE-CODE.md), perfil estático de solo lectura; primera pasada de 45 casos realizada, revisión formal pendiente. Analizar una traza existente con python3 scripts/trial_analysis.py /ruta/des-trial-XXX sin ejecutar Claude.

Seguridad por capas: [diseño de políticas independientes](policies/README.md). Propuesta de adopción explícita, sin instalación ni controles ejecutables todavía. El analizador distingue inventario inicial, intentos fuera del inventario, llamadas directas de escritura y cambios persistentes; no acredita ausencia de efectos externos.

Integración experimental de políticas: [Claude Code](integrations/claude-code/README.md). Opción --policy design-safety para prepare/run, exclusiva del entorno temporal y sin escritura del agente. Las skills siguen autónomas.

Primera muestra exploratoria de política: tres ensayos por configuración en GENERIC-AUTH-SAFE; puerta de aprobación respetada 0/3 sin política y 3/3 con política, selección correcta 2/3 y 0/3 respectivamente. No equivale a aceptación global ni certificación de seguridad. Nueva descripción de design-token-sync en evaluación; [métricas y límites](tests/acceptance/STATUS.md).

Enrutamiento declarativo experimental: [regla independiente](routing/README.md), opt-in --routing skill-selection en prepare/run, compatible con --policy design-safety. No fuerza activación ni concede permisos. Segunda muestra C/D registrada en STATUS.md; nueva integración pendiente de aceptación real.

Control de recursos experimental: detector posterior de turnos, --strict-turn-limit (bloqueo preventivo si versión/mecanismo no acreditados) y --max-tool-calls (supervisor POSIX de llamadas observadas). No son controles de autorización. Véase [límites](tests/acceptance/TURN-LIMIT.md).

Validación local de recursos: 115 pruebas superadas y tres comprobaciones reales con comportamiento de control esperado. Routing ampliado experimentalmente a las 14 responsabilidades por intención y exclusiones; [guía](routing/README.md). Primera pasada de selección completada: 44/45; aceptación funcional completa pendiente. [Evidencias](tests/acceptance/FIRST-PASS.md) y [backlog](tests/acceptance/BACKLOG.md).

Almacenamiento B16: [guía de evidencias privadas](tests/acceptance/STORAGE.md). El CLI guarda evidencias directamente en una raíz persistente configurable, separada del workspace temporal. No cambia los permisos del agente. Inventario, verify, seal y recover son offline.

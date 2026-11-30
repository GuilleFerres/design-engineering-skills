# Design Engineering Skills 2.0

Biblioteca de procedimientos para agentes de diseño y desarrollo, independiente del producto y del framework salvo cuando el objetivo lo exige (por ejemplo, React o Storybook).

**Estado: fase 5 — skills de diseño, integración Figma y sistemas de diseño refactorizadas. Versión de trabajo 2.0.0-alpha.5.** No es todavía una distribución instalable de las 14 skills. Las versiones originales siguen siendo las disponibles para uso operativo.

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

## Distribución futura

Se prevén ZIP individuales y un paquete completo, con metadatos estándar `name` y `description`, rutas relativas y sin dependencias entre skills. La instalación local deberá comprobarse en Claude Code y Cursor; la importación del ZIP completo deberá comprobarse en la aplicación de Claude. No instalar el repositorio fuente: contiene once SKILL.md de autoría con referencias locales pendientes de empaquetado.

## Roadmap

- [x] Arquitectura y contratos comunes.
- [x] Extraer referencias especializadas desde las versiones originales.
- [x] Refactorizar las cuatro skills de diseño.
- [x] Refactorizar las tres skills de integración Figma y desarrollo.
- [x] Refactorizar las cuatro skills de sistemas de diseño.
- [ ] Refactorizar las tres skills de calidad.
- [ ] Implementar empaquetado, validación e instalación.
- [ ] Comparar comportamiento y consumo de contexto frente a la versión original.
- [ ] Publicar 2.0.0 después de superar las pruebas de aceptación.

## Versionado

Se propone SemVer para la distribución completa. Los cambios incompatibles de contratos o comportamiento requieren revisión y documentación. Véase [CHANGELOG.md](CHANGELOG.md).

## Referencias de fase 2

Consulta [trazabilidad](references/EXTRACTION.md) para mantenimiento y los índices de [design](references/design/README.md), [patterns](references/patterns/README.md), [figma](references/figma/README.md), [design-system](references/design-system/README.md) y [testing](references/testing/README.md). Las once skills refactorizadas enlazan directamente solo a recursos pertinentes. Consulta [migración de fases 3 a 5](skills/MIGRATION.md).

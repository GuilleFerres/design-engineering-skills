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
- `scripts/`, `tests/`: futura automatización y pruebas.
- `dist/`: salida generada, nunca fuente de edición; ignorada por Git.

En fase 6 existen las catorce skills de autoría: cuatro de diseño, tres de integración Figma, cuatro de sistemas de diseño y tres de calidad. Sus enlaces locales se resuelven mediante manifest.json; los directorios fuente no son paquetes instalables.

## Contrato de empaquetado (pendiente de implementar)

La fuente de cada skill futura tendrá un manifiesto de construcción separado del frontmatter estándar. El manifiesto declarará los recursos concretos de la raíz que necesita y sus destinos locales. El generador copiará SKILL.md, referencias, assets y scripts declarados a `dist/skills/<nombre>/`, sin enlaces simbólicos ni rutas que salgan del paquete. Los enlaces del SKILL.md apuntarán a esos destinos locales, no a la raíz del repositorio; durante autoría se validarán contra el manifiesto. Las referencias internas también deberán resolverse en el paquete. El generador fallará ante colisiones, destinos inseguros, referencias ausentes o nombres duplicados. No se distribuirán recursos no declarados.

Formato de manifiesto v1 (JSON): schema_version: 1, name y resources (lista de objetos source y destination). source es relativo a la raíz del repositorio y destination al directorio del paquete. No forma parte del frontmatter ni se carga durante la ejecución. El empaquetador futuro deberá validar estas rutas.

Ejemplo de correspondencia:

```text
Fuente: references/core/evidence-protocol.md
Destino: references/evidence-protocol.md
Enlace en SKILL.md: references/evidence-protocol.md
```

El ZIP individual contendrá `<nombre>/SKILL.md` y recursos locales; el ZIP colectivo contendrá los 14 directorios. La estructura exacta admitida por cada interfaz de importación se verificará antes de publicar. No depender de AGENTS.md de esta raíz en los paquetes. Las reglas imprescindibles se incorporarán de forma resumida al SKILL.md.

## Convenciones

Nombres de skills y archivos en kebab-case (salvo nombres convencionales como SKILL.md). Contenido español. Metadatos mínimos estándar, evitando campos exclusivos de un agente. La descripción no repite el procedimiento. Referencias acotadas por tema, con ejemplos identificados como tales. Las versiones de APIs y estándares se verifican cuando sean materiales.

## Validación prevista

1. Estática: YAML, nombres únicos, enlaces locales, recursos declarados, ausencia de secretos y rutas de escape.
2. Portabilidad: instalar una sola skill en entorno limpio y comprobar acceso a referencias sin el repositorio.
3. Activación: casos positivos y negativos para las 14 responsabilidades.
4. Comportamiento: permisos, evidencias, ausencia de herramientas, alcance y entregables.
5. Rendimiento: comparar tareas equivalentes en el mismo agente/modelo, registrar contexto cargado, lecturas y consumo real; no inferir ahorro de tokens solo de líneas.
6. Distribución: comprobar instalación local e importación en las interfaces objetivo, documentar versiones y limitaciones.

No se fija un porcentaje garantizado de ahorro. La reducción de contexto no debe deteriorar resultados ni eliminar controles de seguridad.

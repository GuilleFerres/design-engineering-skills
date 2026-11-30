# Migración de skills — fases 3 a 6

Se utilizaron los SKILL.md de los ZIP originales y las referencias de fase 2. ui-review solo está disponible en su versión compacta inglesa; la versión española ampliada no se ha recuperado. Las nuevas versiones no reemplazan las originales.

| Skill | Líneas originales | Líneas nuevas | SHA-256 original | Recursos |
|---|---:|---:|---|---:|
| ui-review | 44 | 59 | `f15d71e509bc2d74da62a7f9762f69a06f1775afdbde6794b21500966ee3554c` | 15 |
| ux-review | 222 | 62 | `33bf7b871746c0e1924b95df87890489df865198328ed3c33af025c6c8d58619` | 16 |
| ui-redesign | 152 | 69 | `7fba537fda42b185a1cae082e67cb4ee7925dc1bd95d956648367d67f4c6485e` | 19 |
| enterprise-ui | 236 | 62 | `6a0526d652d5b0f7a5cf89d4c4d172f7123a6008ca3897d7d3cd73b9223afa7c` | 15 |

## Conservación de responsabilidades

- ui-review: criterios visuales y hallazgos priorizados; principios y patrones bajo demanda.
- ux-review: recorrido cognitivo, fuentes diferenciadas, riesgo y validación; heurísticas y patrones bajo demanda.
- ui-redesign: propuestas comparables, elección de medio y permisos específicos para prototipos y Figma.
- enterprise-ui: contratos de estado, datos, permisos y transiciones; los ocho patrones residen en referencias.

## Comprobaciones y límites

YAML, correspondencia de nombres, destinos únicos, referencias existentes, resolución local en copia temporal y hashes de archivos originales. No se ha ejecutado Claude Code ni Cursor ni medido tokens. La comprobación de rutas no demuestra comportamiento del agente. Al finalizar fase 3 quedaban diez skills y el empaquetador pendientes.

## Fase 4 — Integración Figma y desarrollo

Fuentes: SKILL.md originales recuperados de los adjuntos de conversación; identificadores de origen y hashes de los ZIP registrados previamente en references/EXTRACTION.md. No se modifican las versiones originales ni las cuatro skills de fase 3.

| Skill | Líneas originales consultadas | Líneas nuevas | Recursos |
|---|---:|---:|---:|
| figma-to-react | 204 | 61 | 15 |
| react-to-figma | 228 | 60 | 14 |
| design-qa | 255 | 72 | 17 |

- figma-to-react: conserva prioridad de reutilización, validación de mappings, protección de contratos de negocio, accesibilidad y comprobación visual local.
- react-to-figma: conserva código en lectura, escritura autorizada en destino explícito, editabilidad obligatoria, reutilización de instancias y validación estructural y visual.
- design-qa: conserva versión aprobada, matriz de cobertura, seis estados de aceptación, veredictos independientes de publicación y corrección autorizada con reverificación.

Las referencias se seleccionan por escenario; no son una lista obligatoria de lectura. Se conserva el formato de manifiesto v1. El presupuesto de líneas es orientativo: las instrucciones compactas preservan los controles críticos. Se validan rutas y destinos mediante inspección estática; no se han realizado pruebas de ejecución en agentes ni de consumo de tokens. Al finalizar fase 4 quedaban siete skills y el empaquetador pendientes.

## Fase 5 — Sistemas de diseño

Fuentes: SKILL.md originales recuperados de los adjuntos de conversación correspondientes a las cuatro skills. Las versiones originales y las siete skills anteriores no se modifican.

| Skill | Líneas originales consultadas | Líneas nuevas | Recursos |
|---|---:|---:|---:|
| design-system-audit | 314 | 60 | 14 |
| component-create | 324 | 64 | 19 |
| design-token-sync | 279 | 61 | 12 |
| storybook-create | 249 | 61 | 16 |

- design-system-audit: conserva inventario, muestra/universo, correspondencia por familia y versión, métricas con denominador, gobernanza, priorización y reverificación; no aplica cambios.
- component-create: conserva orden de reutilización, contrato público, estados, compatibilidad, accesibilidad local, creación editable autorizada y pruebas de consumidores.
- design-token-sync: conserva autoridad por familia, normalización, alias/modos, comparación de tres vías, clasificación de conflictos, aprobación del diff antes de escritura, revalidación, recuperación e idempotencia sin escritura repetida.
- storybook-create: conserva modos, compatibilidad de versión, args/controles, contextos reproducibles, pruebas de interacción, documentación y separación de producción.

Se reutilizan las referencias de fase 2 sin modificarlas. Los manifiestos v1 declaran recursos locales y condiciones de consulta; las reglas de seguridad permanecen dentro del SKILL.md. Se mantiene una extensión inferior al presupuesto orientativo donde no se requiere más texto. Comprobaciones estáticas de estructura, nombres, existencia y unicidad de destinos y enlaces locales; no se han realizado pruebas de ejecución en agentes ni medición de tokens. Al finalizar fase 5 quedaban tres skills de calidad y el empaquetador pendientes.

## Fase 6 — Calidad

Fuentes: SKILL.md originales recuperados de los adjuntos de conversación correspondientes a las tres skills. Las versiones originales y las once skills anteriores no se modifican.

| Skill | Líneas originales consultadas | Líneas nuevas | Recursos |
|---|---:|---:|---:|
| accessibility-review | 182 | 70 | 18 |
| responsive-review | 273 | 65 | 18 |
| visual-regression | 272 | 58 | 11 |

- accessibility-review: conserva objetivo WCAG 2.2 AA, diferencia normativa/técnica/buena práctica, excepciones, pruebas manuales y automáticas, estados por criterio, límites de conformidad y reverificación autorizada. Los seis dominios de evaluación y patrones empresariales permanecen en accessibility-testing.md.
- responsive-review: conserva matriz por riesgo, tamaños exploratorios no obligatorios, límites de breakpoints, distinción viewport/contenedor, scroll localizado, diagnóstico de causa, continuidad funcional, estados de verificación y reverificación.
- visual-regression: conserva modos de operación, referencia aprobada, estabilidad, clasificación de diferencias, tolerancias y máscaras justificadas, autorización de cambios concretos de baseline, seguridad de pruebas ante referencias ausentes, CI y trazabilidad.

Se reutilizan las referencias de fase 2 sin modificarlas. Las reglas críticas permanecen en SKILL.md y los manifiestos v1 declaran recursos locales consultables por escenario. visual-regression queda por debajo del presupuesto orientativo de líneas para evitar duplicidades. Comprobaciones estáticas de metadatos, nombres, existencia y unicidad de destinos y enlaces locales; no se han ejecutado pruebas funcionales en agentes, navegadores ni herramientas de regresión, ni medido consumo de tokens. Las catorce skills de autoría están refactorizadas. Pendientes: empaquetado, instalación aislada, aceptación y distribución.

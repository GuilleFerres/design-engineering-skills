# Conflictos y planificación de sincronización

**Consultar cuando:** se necesite conflictos y planificación de sincronización.

## Establecer fuente de verdad

Determinar qué origen gobierna cada familia de tokens y cada contexto. Puede existir una fuente única o varias con responsabilidades explícitamente separadas.

Registrar para cada grupo:

- Origen canónico y propietario, si está documentado.
- Destinos derivados, dirección de propagación y mecanismo de transformación.
- Versión o revisión de origen y destino.
- Última base común verificable, si existe.
- Política de edición, revisión, publicación y excepciones.

Distinguir archivos fuente de archivos generados. No editar artefactos generados directamente cuando exista un generador autorizado.

Si no hay fuente de verdad definida, proponer opciones y continuar únicamente con comparación. No resolver conflictos mediante el último timestamp, por similitud de nombres o por preferencia del agente.

## Comparación y clasificación de diferencias

Para cada token y contexto clasificar:

- Alineado: correspondencia y equivalencia verificadas.
- Solo origen o solo destino: presencia unilateral comprobada dentro del alcance.
- Divergencia de valor: valor efectivo diferente.
- Divergencia semántica: significado, alias o tipo incompatibles.
- Divergencia de modos: faltan contextos o difieren sus valores.
- Renombrado candidato o confirmado.
- Conflicto: ambos lados cambiaron de manera incompatible respecto a una base común verificable.
- Indeterminado: falta acceso, versión, mapping o base suficiente.
- Excepción aprobada: diferencia documentada y autorizada.

Cuando exista base común, realizar comparación de tres vías (base, origen actual, destino actual). Distinguir cambios unilaterales, cambios coincidentes y cambios concurrentes incompatibles. Sin base común, no atribuir autoría ni declarar conflicto concurrente confirmado.

No interpretar una ausencia como orden de eliminación. No declarar obsoleto un token únicamente porque no se encontraron referencias en una búsqueda textual; considerar usos dinámicos, paquetes externos y transformaciones.

## Plan de sincronización

Preparar un diff legible antes de aplicar cambios. Para cada operación indicar:

- ID, origen, destino y contexto.
- Acción: crear, actualizar valor, actualizar alias, ampliar modo, renombrar, deprecar o eliminar (último recurso).
- Valor anterior y propuesto, incluyendo referencia y tipo.
- Justificación y dirección de propagación.
- Consumidores afectados, riesgo y confianza.
- Validación y estrategia de reversión.

Ordenar dependencias de manera que los alias siempre tengan destinos válidos: crear fundamentos antes que referencias, migrar consumidores antes de retirar nombres antiguos. Para renombrados, preservar identificadores y aliases de compatibilidad cuando el sistema lo permita.

Separar cambios seguros de cambios incompatibles. Considerar incompatibles las eliminaciones, cambios de tipo, renombrados públicos y alteraciones semánticas; evaluar también cambios de valor de gran impacto visual.

No mezclar refactorizaciones, actualizaciones de herramientas ni cambios estéticos no solicitados. Proponer lotes pequeños y revisables.

Antes de aplicar, pedir resolución de conflictos y aprobación explícita del diff, destino y operaciones. Si solo se solicita planificar, finalizar aquí.

## Procedencia

Síntesis de `design-token-sync` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

# Alias, dependencias y modos

**Consultar cuando:** se necesite alias, dependencias y modos.

## Alias, dependencias y temas

Construir un grafo de referencias cuando existan alias. Verificar referencias rotas, ciclos, incompatibilidad de tipos y referencias a tokens deprecados.

Preservar la cadena de alias y no sustituirla por valores resueltos salvo que el formato de destino lo requiera. Si se aplana una referencia, mantener trazabilidad en el informe o manifiesto autorizado.

Resolver los alias según el modo efectivo y las reglas del origen. Verificar dependencias entre colecciones y temas; no combinar modos por coincidencia de nombre.

Inventariar temas claros y oscuros, marcas, densidades y plataformas según el proyecto. Distinguir temas de modos independientes. No generar todas las combinaciones cartesianas sin necesidad.

Identificar valores ausentes, fallback intencionado, modo por defecto y overrides. No inventar valores de modo ni asumir que las colecciones de Figma corresponden directamente a selectores CSS.

## Procedencia

Síntesis de `design-token-sync` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

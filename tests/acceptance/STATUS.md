# Estado de evidencias — alpha.8

## Fase 7 (resultado local aportado por el usuario)

En el checkout de feat/design-engineering-skills-v2 correspondiente a alpha.7, salida de terminal compartida en conversación:

- python3 scripts/skills.py validate: 14 skills válidas para contrato v1, avisos de descripción Claude web.
- python3 -m unittest discover -s tests -v: Ran 14 tests in 0.143s; OK, incluida RepositoryTests.test_catalog_and_all_packages.
- python3 scripts/skills.py build: 14 paquetes individuales + ZIP colectivo generados (15 ZIP).

Es evidencia aportada por el usuario, no una nueva ejecución remota. No incluye activación en agentes.

## Fase 8

| Comprobación | Estado |
|---|---|
| 14 descripciones de 150–187 caracteres | Verificación estática en preparación del cambio |
| Cuerpo de cada SKILL.md preservado | Comparación de contenido antes de crear árbol |
| 43 casos y referencias esperadas | Revisión estática contra manifiestos |
| Pruebas unitarias con fixtures alpha.8 | 25/25 superadas en entorno temporal (13 distribución, 12 evaluador), 0,038 s; hashes del código y pruebas contrastados con árbol Git | 
| Dos pruebas integrales del catálogo y build completo alpha.8 | Superadas en el equipo del usuario |
| Importación Claude web | Pendiente |
| Descubrimiento y activación Claude Code/Cursor/Claude web | Pendiente |
| Comportamiento, seguridad y referencias reales | Pendiente |
| Comparación pareada con originales y tokens | Pendiente |

El entorno temporal no puede clonar GitHub por resolución DNS. Las dos pruebas de catálogo real se excluyeron expresamente de la ejecución local de 25 pruebas; no se contabilizan como aprobadas. Posteriormente el usuario ejecutó la suite completa: 27/27 en 0,185 s, validación Claude app sin avisos, 15 ZIP generados y 43 casos estructuralmente válidos (salida de terminal aportada). No se dispone de trazas reales de agente ni de métricas comparables. Los resultados de aceptación están vacíos intencionadamente. La fase 8 queda preparada, no aceptada funcionalmente. No publicar 2.0.0 hasta resolver las puertas de salida del protocolo.

## Fase 8.2

Laboratorio Atlas añadido con defectos deliberados y guía de evaluación. Node 22.16.0 y npm 10.9.2 disponibles en el entorno de creación, pero registry.npmjs.org no resuelve por DNS. No se ha instalado dependencias, generado lockfile, ejecutado typecheck, build, Storybook ni navegador. Pendiente validación local y congelación del lockfile. No se han ejecutado agentes.

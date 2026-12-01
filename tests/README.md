# Pruebas de distribución

Ejecutar desde el checkout completo con Python 3.10+:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/skills.py validate
python3 scripts/skills.py build
```

La suite usa unittest y directorios temporales; no escribe en HOME ni en proyectos reales, no instala paquetes, no accede a la red y no requiere agentes.

Cobertura: catálogo, metadatos, JSON con claves duplicadas, recursos ausentes, enlaces internos/transitivos y ejemplos de código, escapes, colisiones y symlinks, ZIP autónomos/reproducibles, protección de dist, instalación y actualización, dry-run, instalaciones no gestionadas, cambios manuales y reversión ante un fallo simulado.

La prueba RepositoryTests.test_catalog_and_all_packages verifica el catálogo real de 14 skills, contenido de 15 ZIP y su instalación en un destino temporal. En fase 7 se ejecutaron 13 pruebas de fixtures con éxito; la prueba integral no se ejecutó por falta de checkout completo en el entorno de ejecución. Se probaron adicionalmente las cuatro skills reales disponibles de fase 3 (build repetido e instalación aislada en ambas rutas). Se comprobaron nombres, manifiestos y enlaces directos de las 14 en el repositorio remoto. Pendiente ejecutar la suite integral en el checkout actualizado, probar los agentes reales, otras plataformas, importación Claude web y consumo de contexto.

El comando validate --claude-app devuelve error esperado mientras las descripciones superen 200 caracteres; no es una prueba de activación de Claude.

# Sistema de distribución

Versión experimental 2.0.0-alpha.7. Python 3.10+, sin dependencias externas. El CLI se ejecuta desde un checkout de confianza; no accede a la red, no ejecuta recursos de las skills y no modifica Git.

## Validación y construcción

```bash
python3 scripts/skills.py validate
python3 scripts/skills.py build
python3 -m unittest discover -s tests -v
```

Validate comprueba los 14 nombres, metadatos (subconjunto YAML del repositorio: name y description: >-), manifiestos JSON v1, archivos regulares, enlaces locales Markdown, rutas portables y colisiones. Los enlaces a archivos declarados deben resolverse en el paquete; las referencias deben ser alcanzables desde SKILL.md. No comprueba enlaces externos ni anchors, no es un parser Markdown/YAML universal ni escáner de secretos.

Build produce:

- dist/skills/<nombre>/SKILL.md y recursos locales declarados.
- dist/zips/<nombre>.zip: un ZIP por skill, con su carpeta como raíz.
- dist/zips/design-engineering-skills.zip: las 14 carpetas para distribución colectiva manual.
- dist/index.json: versión, hashes SHA-256 de archivos/ZIP y por skill.

Los ZIP se ordenan y usan fecha fija y ZIP_STORED. La misma entrada produce los mismos bytes. Un build repetido no escribe si no hay cambios; rechaza sobrescribir un árbol generado modificado o sin índice. Los resultados no se versionan. No contiene manifest.json de autoría en los paquetes.

## Instalación personal o de proyecto

```bash
# Previsualizar, sin escribir nada
python3 scripts/skills.py install --target claude-code --dry-run

# Instalar las 14 skills para todos los proyectos locales
python3 scripts/skills.py install --target claude-code
python3 scripts/skills.py install --target cursor

# Una selección para un proyecto concreto
python3 scripts/skills.py install --target cursor --scope project --project /ruta/proyecto --skill ui-review --skill responsive-review

# Actualizar, desde un checkout actualizado y revisado
python3 scripts/skills.py update --target claude-code --dry-run
python3 scripts/skills.py update --target claude-code
```

| Target | User (predeterminado) | Project |
|---|---|---|
| claude-code | ~/.claude/skills/ | <proyecto>/.claude/skills/ |
| cursor | ~/.cursor/skills/ | <proyecto>/.cursor/skills/ |

Usa --project solo con --scope project, sobre un directorio existente. --skill se puede repetir; sin selección, install instala las 14 y update solo actualiza las gestionadas en ese destino. No se consulta Git ni se descargan actualizaciones; actualiza el checkout de forma explícita antes de ejecutar update. No confundir la instalación local con sincronización cloud o publicación de equipo.

El registro .design-engineering-skills-state.json se guarda en .claude/ o .cursor/, fuera de skills/. No borres ni edites el registro para forzar una instalación. Una skill existente sin registro, con archivos añadidos/eliminados/modificados, symlinks o colisiones de nombre provoca un error antes de aplicar cambios. Se conservan las demás skills, configuración y archivos ajenos. No hay opción force ni adopción automática. Si tienes las versiones 1.x instaladas manualmente, revisa y guarda una copia fuera de las rutas de descubrimiento antes de retirarlas manualmente; después instala 2.0. Para probar sin tocar tus skills globales, elige un proyecto temporal limpio.

La operación utiliza staging temporal y bloqueo cooperativo, y restaura destinos previos ante excepciones ordinarias. No ejecutes dos procesos sobre el mismo destino ni edites las skills durante la operación. No se garantiza atomicidad frente a interrupción abrupta o procesos externos. Si se conserva .des-stage-* por una reversión fallida, revisa su contenido y recupera manualmente antes de volver a ejecutar; un bloqueo residual solo se retira manualmente tras comprobar que no existe otro proceso. Guarda copias propias si necesitas conservar versiones históricas.

## Claude web

La documentación de Claude indica ZIP individual con carpeta raíz y una descripción de hasta 200 caracteres. Las 14 descripciones actuales exceden este límite. Se genera el paquete sin alterar los SKILL.md y se advierte en validate/build; la comprobación estricta siguiente devuelve error hasta resolverlo:

```bash
python3 scripts/skills.py validate --claude-app
```

No se garantiza que los ZIP actuales sean admitidos por Claude web. Tras resolver el límite, probar la importación de cada ZIP individual en Customize > Skills y su activación. El ZIP colectivo no se considera importable como una única skill.

Documentación consultada: https://code.claude.com/docs/en/skills ; https://cursor.com/docs/skills ; https://support.claude.com/en/articles/12512198-how-to-create-custom-skills .

## Límites de fase 7

Se han probado fixtures y cuatro skills originales de la fase 3 en carpetas temporales. Las rutas están documentadas por los proveedores; el descubrimiento y activación efectivos, compatibilidad en distintas plataformas, importación web y medición de tokens se validarán en fase 8. No se añade ni modifica CI sin autorización.

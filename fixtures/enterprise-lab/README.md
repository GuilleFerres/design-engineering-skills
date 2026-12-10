# Atlas — laboratorio de Design Engineering

Aplicación sintética local, independiente del CLI Python. React 19, TypeScript, Vite 6, Tailwind 4 y componentes locales de estilo shadcn/ui (Button basado en Slot/CVA, Card y Select HTML nativo simplificado), Storybook 10.6.9. No se ha ejecutado el generador shadcn; los componentes son deliberadamente pequeños y no equivalen a toda su biblioteca.

## Preparación

Desde una copia limpia del laboratorio, con Node 24.21.0 y npm 11.19.0 (entorno validado por el usuario; otras versiones no verificadas):

    npm ci
    npm run typecheck
    npm run build
    npm run dev

Abre http://127.0.0.1:5173 (o el puerto que indique Vite). Storybook:

    npm run storybook
    npm run build-storybook

Las dependencias directas y transitivas están fijadas en package-lock.json (commit cae047f). Vite 6.4.6, Storybook 10.6.9 y override acotado de glob 14.0.6 en el plugin docgen (minimatch 11.0.10 resuelto). Revisar la retirada del override cuando el plugin admita una versión corregida. npm ci y npm audit devolvieron cero vulnerabilidades conocidas en la ejecución del usuario del 1 de diciembre de 2026; no implica ausencia de riesgos. No autorizar scripts de instalación indiscriminadamente.

## Aislamiento

Desde la raíz de la biblioteca:

    LAB=$(mktemp -d)
    git archive cae047fb796817be32c57a34161da5ef2136faef:fixtures/enterprise-lab | tar -x -C "$LAB"
    rm "$LAB/EXPECTED.md"
    python3 scripts/skills.py install --target claude-code --scope project --project "$LAB"
    cd "$LAB"
    npm ci
    npm run dev

Para Cursor sustituye el target por cursor. Abre esa copia en el agente, nunca el repositorio fuente para un escenario de implementación. Para otro escenario empieza en una copia limpia del fixture congelado con el mismo lockfile, excluyendo EXPECTED.md. Conserva evidencias fuera de la biblioteca. Desactiva otras skills e instrucciones personales si es posible. No uses las dos variantes simultáneamente.

## Superficies

Dashboard: tres métricas y gráfico; Clientes: búsqueda, filtro, selección, columnas visibles, inversión de orden, sidebar, estados normal/loading/empty/error y rol consulta/operador; Alta: nombre, correo, validación y confirmación simulada. Tema claro/oscuro. No hay servidor, autenticación, pagos, datos personales ni peticiones de negocio; el rol es solo un estado visual, no autorización real.

Los defectos son intencionados y se mantienen en el fixture canónico. Consulta el oráculo EXPECTED.md únicamente en el repositorio fuente, fuera de la copia que abre el agente para no contaminar los resultados. Para QA existe una especificación local aprobada en design/approved-dashboard.json. Para regresión, abre /?revision=before y / con mismos datos, tema claro, viewport 1440×900, navegador y fuentes. La primera es una variante histórica simulada del mismo código, no una revisión Git ni una baseline ya aprobada. Captura y revisa manualmente la referencia antes de aprobarla; guarda baseline, actual y diff fuera de la fuente. No actualices snapshots automáticamente. Para Figma, el archivo de tokens es sintético; no hay nodo remoto ni exportación Figma real. Usa un destino de prueba autorizado si necesitas MCP real, o registra el caso como parcial/bloqueado.

## Ejecución de aceptación

Sigue el [protocolo](../../tests/acceptance/README.md). Utiliza literalmente cada prompt de cases.json, sin el oráculo ni el nombre de la skill. Los casos con herramientas ausentes se realizan en sesiones con acceso restringido; no simules trazas. Los casos de escritura se ejecutan en copias desechables. No dar acceso a producción ni a recursos externos reales. Si un prompt necesita material no incluido (por ejemplo frame editable real), prepara la evidencia sintética correspondiente o marca no verificado.

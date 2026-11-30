---
name: storybook-create
description: >-
  Crea, actualiza o verifica stories y documentación interactiva de componentes existentes en Storybook: API real, variantes, estados, composición, controles y pruebas de interacción. Úsala también para planificar su incorporación; no para cambiar contratos de producción ni instalar infraestructura sin permiso.
---

# Storybook Create — Documentación y catálogo de componentes

## Objetivo
Representar capacidades reales de componentes mediante ejemplos aislados, reproducibles y útiles para diseño, desarrollo y QA.

## Alcance y modos
- Planificar: inventario y propuesta sin escritura. Crear/actualizar: stories, docs y fixtures necesarios solicitados. Verificar: render, controles y pruebas disponibles.
- No rediseña, audita globalmente ni modifica el contrato o implementación del componente; documenta defectos de producción aparte. No exige otras skills.

## Reglas esenciales
- Respeta instrucciones, paquetes, exports públicos, cambios ajenos y stack/versiones reales; responde en español salvo petición contraria.
- No modifiques producción, APIs, dependencias, configuración global, CI, Figma, Code Connect, baselines aprobadas ni publiques, hagas commit, push o merge sin autorización específica.
- Si Storybook no existe, presenta plan compatible; no ejecutes inicializadores ni instales paquetes/addons automáticamente. No mezcles APIs de versiones.
- Usa fixtures sintéticos deterministas, sin backend de producción, credenciales, datos personales/financieros o acciones reales; no transfieras material privado a servicios no autorizados.
- No inventes props, variantes, estados, enlaces, capacidades ni resultados. No ocultes defectos con mocks, estilos o desactivación de reglas. No declares conformidad WCAG por pruebas aisladas.

## Procedimiento
1. Identifica paquete propietario, gestor, package.json/lockfile, scripts, versión Storybook, framework/renderer/builder/addons y configuración de pruebas. Lee componentes, tipos, defaults, consumidores, estilos, tokens, temas, fuentes, iconos, i18n, providers, mocks y convenciones pertinentes.
2. Define propósito, uso/no uso, API pública, eventos/defaults, variantes, tamaños, estados reales, composición, contextos y requisitos accesibles. Prepara matriz de escenarios representativos según riesgo: default, variantes, interacción, estados, extremos, composición, temas/densidad y responsive. No generes producto cartesiano; documenta carencias sin simular soporte.
3. Usa CSF compatible con versión y framework; en TypeScript con CSF 3, Meta/StoryObj/satisfies si encajan. Respeta ubicación, taxonomía, títulos, exports e IDs estables. Usa componente real y export público, sin copiar implementación; extrae fixtures solo si se reutilizan.
4. Define args comunes en meta y diferencias por story; distingue default real de demostración. Prefiere args serializables, mapping/render para tipos complejos, argTypes/Controls útiles sin duplicar tipos ni permitir combinaciones inválidas. Documenta restricciones y unidades.
5. Representa callbacks con espías/Actions compatibles; registrar evento no equivale a aserción. Para componentes controlados, sincroniza args y eventos con patrón existente; usa wrapper compatible con hooks si requiere estado local. Comprueba coherencia de controles e interacción.
6. Reutiliza decorators/providers (tema, router, formularios, caché, traducciones) al nivel más pequeño necesario. Reutiliza mocks existentes (p. ej. MSW si está instalado), carga/error/vacío/éxito controlados; restablece estado, cachés y mocks entre casos. No uses fechas actuales, azar no controlado, temporizadores arbitrarios o peticiones reales. Mantén dependencias de testing fuera del bundle de producción según arquitectura.
7. Documenta intención antes de uso técnico: import público, ejemplo mínimo, props/defaults/eventos, variantes/estados, restricciones, composición correcta/incorrecta, teclado/foco/etiquetas, contexto, adaptación, i18n y temas. Usa Autodocs o MDX según versión/convención; evita duplicar tipos generables. Solo indica deprecación si documentada; enlaces Figma únicamente aprobados y comprobados.
8. Añade play cuando aporte valor y exista soporte. Usa consultas semánticas, eventos reales y aserciones observables; espera condiciones asíncronas, contempla canvas y portals, verifica callbacks si son contrato. Evita sleeps y selectores frágiles. No dupliques toda la suite E2E/unitaria; separa story de demostración inicial si play altera su estado.
9. En tablas/filtros/formularios usa fixtures pequeños para vacío, paginación, contenido largo, selección, errores y permisos simulados solo si el contrato los soporta. En compuestos documenta piezas públicas; no reimplementes lógica empresarial. En monorepos conserva alias, scripts y configuración compartida, sin imports internos evitables.
10. Respeta temas/tokens y dimensiones representativas; diferencia canvas de responsive real. Usa pruebas/addon accesibles existentes, no ocultes fallos. Si hay regresión visual, prepara escenarios estables sin crear/aprobar/actualizar baselines automáticamente.
11. Revisa diff; ejecuta lint, tipado, pruebas y build Storybook existentes pertinentes y autorizados. Si hay navegador, comprueba stories, controles, temas, interacciones, consola y recursos. Distingue inspección estática, build, ejecución y comprobación visual; no declares funcionamiento sin ejecución.
12. Registra defectos de producción por separado y solicita autorización para corregirlos; no cambies contratos para satisfacer Controls. Comunica bloqueos y comandos pendientes.

## Referencias bajo demanda
Consulta solo lo pertinente; declara recursos ausentes y continúa con lo verificable.

- [storybook-stories](references/storybook-stories.md): Para formato, escenarios y documentación.
- [interaction-testing](references/interaction-testing.md): Para comprobar estados, eventos, teclado y foco.
- [accessibility-testing](references/accessibility-testing.md): Para comprobaciones locales de accesibilidad.
- [responsive-testing](references/responsive-testing.md): Si hay tamaños, contenedores o contenido adaptable.
- [browser-testing](references/browser-testing.md): Si se necesita comprobar renderizado.
- [deterministic-data](references/deterministic-data.md): Para fixtures, mocks y condiciones reproducibles.
- [component-contracts](references/component-contracts.md): Para evaluar o definir contratos, anatomía y variantes.
- [themes-and-modes](references/themes-and-modes.md): Si existen temas, modos o alias.
- [data-tables](references/data-tables.md): Para escenarios de tablas existentes.
- [filters-and-search](references/filters-and-search.md): Para filtros y búsqueda.
- [complex-forms](references/complex-forms.md): Para formularios existentes.
- [async-states](references/async-states.md): Para estados asíncronos.
- [operating-rules](references/operating-rules.md): Antes de escribir o ejecutar pruebas con efectos.
- [context-discovery](references/context-discovery.md): Si necesitas ampliar contexto o elegir fuentes.
- [evidence-protocol](references/evidence-protocol.md): Para documentar evidencia y limitaciones.
- [skill-routing](references/skill-routing.md): Solo ante ambigüedad de responsabilidades.

## Entregable y cierre
- Componentes y objetivo, versión/framework/convenciones comprobadas, matriz de stories (escenario, finalidad, estado y prueba).
- Archivos creados/modificados o propuesta si planificación; documentación y ejemplos fieles a API real.
- Validación por comando/comprobación: aprobado, fallido, no ejecutado, no aplicable; evidencia y limitaciones.
- Carencias y siguientes pasos fuera de alcance. Cierra con escenarios reproducibles, mocks seguros, controles compatibles, convenciones respetadas y producción intacta.

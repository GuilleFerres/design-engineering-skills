# Criterios y pruebas de accesibilidad

**Consultar cuando:** se evalúen barreras o requisitos WCAG.

Referencia de las skills originales: WCAG 2.2 AA por defecto. Verificar criterios y excepciones en https://www.w3.org/TR/WCAG22/ y patrones en https://www.w3.org/WAI/ARIA/apg/. No declarar conformidad por una captura o una prueba automatizada aislada.


### 1. Percepción y presentación

- Comprueba alternativas textuales significativas; imágenes decorativas deben quedar excluidas cuando corresponda. Revisa iconos, gráficos, imágenes funcionales y contenido multimedia.
- Mide contraste sobre colores efectivos, considerando transparencia, fondos y estados. Como referencia WCAG AA: texto normal 4,5:1, texto grande 3:1 (1.4.3); información visual necesaria de controles y gráficos 3:1 cuando aplica (1.4.11). Comprueba las definiciones y excepciones oficiales; no redondees ratios para aprobar.
- Comprueba que el color no sea el único medio para transmitir información (1.4.1).
- Evalúa ampliación de texto al 200 %, reflujo a 320 píxeles CSS de ancho para contenido de desplazamiento vertical (o 256 píxeles CSS de alto para contenido horizontal), y ajustes de espaciado de texto según 1.4.4, 1.4.10 y 1.4.12. Considera excepciones justificadas, por ejemplo tablas que requieran dos dimensiones; no extiendas la excepción a toda la página.
- Revisa contenido al pasar el puntero o recibir foco (1.4.13), subtítulos, transcripciones y audiodescripción cuando sean aplicables.
- Comprueba destellos, contenido en movimiento, controles de pausa y respeto a preferencias de movimiento reducido; distingue recomendación de requisito normativo.

### 2. Semántica y estructura

- Prioriza HTML nativo antes de ARIA. Revisa botones, enlaces, campos, listas, tablas, encabezados y regiones.
- Comprueba relaciones programáticas, orden de lectura, idioma de página y partes, nombres accesibles, roles, valores y estados.
- Verifica que el texto visible esté incluido en el nombre accesible cuando aplique (2.5.3).
- Evita elementos interactivos anidados, IDs ambiguos, referencias ARIA rotas y controles enfocados ocultos a tecnologías de asistencia.
- No añadas roles redundantes ni ARIA como sustituto de comportamiento nativo. Los patrones APG orientan la implementación, no certifican conformidad.

### 3. Teclado y foco

- Recorre con Tab y Shift+Tab; usa Enter, Espacio, flechas, Escape u otras teclas según el patrón del componente.
- Verifica acceso a todas las funciones, orden lógico y ausencia de trampas de teclado (2.1.1, 2.1.2, 2.4.3).
- Comprueba foco visible (2.4.7) y que el elemento enfocado no quede completamente oculto por contenido creado por el autor (2.4.11). No confundas este requisito AA con el criterio AAA de apariencia del foco.
- Revisa foco inicial, contención en diálogos modales, cierre y retorno al elemento apropiado; no atrapes el foco en controles no modales.
- Evalúa saltos de contenido repetido, navegación SPA, elementos desmontados, cambios de ruta y actualizaciones dinámicas.
- Evita tabindex positivo y secuencias artificiales; comprueba atajos de una sola tecla y sus excepciones.

### 4. Puntero y objetivos interactivos

- Verifica alternativas a gestos complejos y a arrastrar elementos (2.5.1, 2.5.7), considerando excepciones normativas.
- Revisa cancelación del puntero y activación accidental (2.5.2).
- Evalúa objetivos de al menos 24 × 24 píxeles CSS o las excepciones de tamaño/espaciado aplicables (2.5.8). No confundas este mínimo AA con 44 × 44, objetivo AAA de 2.5.5, o recomendaciones de plataforma.
- Comprueba que acciones no dependan exclusivamente de hover, precisión motora o gestos multipunto.

### 5. Formularios, errores y autenticación

- Comprueba etiquetas persistentes, instrucciones, propósito de campos, agrupaciones y asociación de errores.
- Verifica identificación y sugerencias de corrección cuando proceda (3.3.1–3.3.3).
- Evalúa prevención de errores en operaciones legales, financieras o modificación/eliminación de datos (3.3.4); comprueba mecanismos aplicables de reversión, revisión o confirmación.
- Revisa entrada redundante (3.3.7), ayuda coherente (3.2.6) y autenticación accesible (3.3.8), incluyendo alternativas a pruebas cognitivas y compatibilidad con gestores de contraseñas cuando aplique.
- Comprueba límites temporales, aviso de expiración y recuperación según los criterios aplicables. No asumas que todo límite temporal incumple.

### 6. Estados dinámicos y tecnologías de asistencia

- Verifica anuncios de resultados, errores, progreso y confirmaciones sin mover el foco innecesariamente (4.1.3 cuando corresponda).
- Comprueba nombre, rol, valor y cambios de estado (4.1.2).
- Utiliza regiones vivas con moderación; evita anuncios repetidos y alertas intrusivas.
- Si tienes acceso a lector de pantalla, registra combinación real de sistema, navegador y lector (NVDA, VoiceOver, JAWS u otros), pasos y salida observada. El árbol de accesibilidad no equivale a probar un lector de pantalla.
- Comprueba orden de lectura, navegación por encabezados y regiones, controles personalizados y actualización de estados.

## Patrones empresariales: pruebas específicas

Aplica únicamente a los patrones presentes; no redefinas sus requisitos funcionales.

- Tablas: encabezados asociados, título o contexto, estado de ordenación, acciones por fila distinguibles, selección anunciada y navegación coherente. Usa tabla nativa para datos tabulares; un grid interactivo requiere gestionar su patrón completo de teclado.
- Columnas dinámicas: comprueba alternativas accesibles a arrastrar, nombres de controles, foco tras reordenar u ocultar y lectura de encabezados. Revisa scroll horizontal y contenido fijo que oculte el foco.
- Filtros: etiquetas, eliminación individual, recuento anunciado sin exceso y conservación de foco al actualizar resultados.
- Operaciones masivas: selección inequívoca, alcance comprensible, confirmación accesible y comunicación de éxitos o fallos parciales.
- Dashboards y gráficos: alternativas textuales o tabulares equivalentes a la información relevante; leyendas no dependientes solo del color; controles operables con teclado.
- Diálogos, menús, selects y pestañas: nombres, estados, roles, foco y teclado según el patrón real, no solo apariencia visual.
- Formularios y permisos: errores asociados, acciones restringidas comprensibles cuando proceda y estados no comunicados exclusivamente con color.
- Datos virtualizados o asíncronos: verifica que la información necesaria sea accesible y que cambios de contenido no interrumpan tareas o destruyan el foco.

## Procedencia

Síntesis de `accessibility-review` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

# Tablas y listados de datos

**Consultar cuando:** la tarea incluya tablas y listados de datos.

Elegir tabla cuando la tarea exige comparar registros por atributos; elegir lista o tarjetas cuando predominan la lectura individual o el contenido heterogéneo. No sustituir tablas por tarjetas por razones exclusivamente estéticas.

Definir cuando corresponda:

- Identificador estable por fila, columnas, tipos de datos, acciones y estados.
- Ordenación simple o múltiple, orden inicial y desempate estable; indicar si es global o limitada a los registros cargados.
- Paginación por página, cursor o carga progresiva según la API y la necesidad de ubicación o comparación. No simular totales desconocidos.
- Columnas visibles, orden, anchura, redimensionado, fijación y restauración de configuración. Definir restricciones justificadas y comportamiento de nuevas columnas.
- Scroll horizontal y vertical, cabeceras fijas cuando sean útiles y límites que eviten ocultar datos bajo columnas fijadas.
- Representación de texto largo, nulos, ceros, datos no disponibles y valores restringidos sin confundir sus significados.
- Formato local de fechas, números, moneda y unidades; no sumar ni comparar importes de monedas distintas sin una regla válida.
- Selección por identificador, no por índice ni posición de columna; no depender de un orden fijo si es configurable.
- Acciones por fila y expansión de detalle sin interferir con selección, navegación o interacción por teclado.
- Persistencia de preferencias por usuario, ámbito y pantalla según necesidades y privacidad; definir valores iniciales y restablecimiento.

En tablas dinámicas, especificar expresamente qué ocurre al ordenar, filtrar, paginar, cambiar columnas y volver desde un detalle. Para grandes volúmenes, valorar consulta remota y virtualización sin imponerlas; comprobar sus efectos sobre teclado, lectores de pantalla, selección y exportación.

## Comprobación complementaria

Comprobar encabezados asociados, alternativas a arrastrar columnas, foco tras reordenar, alineación de valores y scroll localizado. No tratar automáticamente una tabla como grid ni convertirla en tarjetas al reducir ancho.

## Procedencia

Síntesis de `enterprise-ui`, `accessibility-review`, `responsive-review`, `ux-review`, `ui-redesign` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

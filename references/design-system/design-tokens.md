# Modelo, equivalencia y mapeo de tokens

**Consultar cuando:** se necesite modelo, equivalencia y mapeo de tokens.

## Inventario y modelo normalizado

Construir un inventario interno preservando los datos originales. Para cada token registrar cuando esté disponible:

- Identificador estable, ruta, nombre original y nombre normalizado.
- Tipo: color, dimensión, número, tipografía, familia tipográfica, peso, duración, sombra, borde, gradiente u otro.
- Nivel: primitivo, semántico o de componente; no imponer esta clasificación si el sistema utiliza otra.
- Valor original, valor resuelto, unidad y referencia o alias.
- Colección, tema, modo, plataforma y contexto de resolución.
- Descripción, estado de deprecación, restricciones y consumidores conocidos.
- Procedencia, versión, ID de Figma o ubicación en código.

Preservar metadatos y extensiones desconocidas. Si se utiliza el formato DTCG, respetar la versión declarada, `$type`, `$value`, `$description`, referencias y reglas de herencia de tipos correspondientes. No confundir un JSON propietario de Tokens Studio con un documento DTCG compatible.

No migrar formatos como efecto secundario de sincronizar valores. Consultar la especificación oficial pertinente cuando la sintaxis o versión resulte dudosa.

## Normalización y equivalencia

Normalizar para comparar, no para sobrescribir indiscriminadamente.

- Colores: comparar espacio de color, canales, alfa y conversiones verificables. No perder gama cromática al convertir a HEX; distinguir opacidad del color de opacidad de capa.
- Dimensiones: conservar unidades. Convertir rem a px solo con el tamaño raíz y contexto conocidos; no equiparar porcentajes o unidades relativas sin contexto.
- Tipografía: conservar familias y fallbacks, peso, tamaño, interlineado y espaciado; distinguir valores absolutos, relativos y compuestos.
- Sombras y bordes: mantener orden de capas, desplazamientos, desenfoque, extensión, tipo y color.
- Duraciones y números: convertir unidades únicamente cuando sean equivalentes; conservar precisión y significado.
- Gradientes y otros compuestos: conservar orden, posiciones, referencias y propiedades soportadas; documentar pérdidas.

Distinguir igualdad literal, equivalencia tras transformación e igualdad del valor resuelto. Dos tokens con el mismo valor no necesariamente tienen la misma función semántica.

No imponer una tolerancia universal de redondeo. Utilizar la precisión acordada o documentar cualquier aproximación propuesta.

## Correspondencias entre sistemas

Resolver el mapeo en este orden:

1. Identificadores estables o mappings explícitos existentes.
2. Ruta y nombre canónicos documentados.
3. Correspondencia semántica, tipo y contexto comprobados.
4. Candidatos por similitud de nombre o valor, solo como sugerencias pendientes.

Registrar relaciones uno a uno, uno a varios y varios a uno. No fusionar tokens que tengan el mismo valor pero diferentes responsabilidades.

Ejemplo ilustrativo (no imponer esta nomenclatura):

| Figma | Fuente JSON | CSS |
|---|---|---|
| Color/Action/Primary | color.action.primary | --color-action-primary |
| Space/Control/Gap | space.control.gap | --space-control-gap |

Comprobar colisiones de nombres después de transformaciones (mayúsculas, separadores, prefijos, kebab-case). Mantener un mapping explícito para renombrados y excepciones si el proyecto ya lo utiliza o el usuario lo aprueba.

Code Connect puede aportar contexto de consumidores, pero no constituye un mecanismo de sincronización de tokens.

## Procedencia

Síntesis de `design-token-sync` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

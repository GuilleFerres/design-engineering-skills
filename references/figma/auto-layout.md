# Equivalencias de layout

**Consultar cuando:** se traduzca una estructura entre Figma y CSS.

| Figma | CSS / interpretación |
|---|---|
| Auto Layout | Flexbox o Grid según intención |
| Hug | Tamaño intrínseco |
| Fill | Expansión según contenedor |
| Fixed | Tamaño explícito justificado |
| Gap y padding | Espaciado, preferiblemente tokens |
| Constraints | Relaciones de tamaño y posición |

No copiar coordenadas como estrategia general. Posición libre/absoluta para overlays cuando corresponda. CSS Grid puede requerir frames anidados; documentar aproximaciones de sticky, clipping, scroll, virtualización y media queries. Revisar texto largo y tamaños reales. No inventar comportamiento responsive a partir de un único frame.

## Procedencia

Síntesis de `figma-to-react`, `react-to-figma` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

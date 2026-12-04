# Comparación visual y tolerancias

**Consultar cuando:** se comparen dos representaciones visuales.

Separar referencia aprobada de Figma (conformidad) de baseline histórica (regresión). Igualar estado, datos, idioma, tema, viewport, escala y fuentes. Preferir medidas del nodo y estilos computados cuando existan. Registrar esperado, observado, unidad y diferencia; comprobar layout, tipografía, colores, componentes, estados y recursos.

Conservar baseline, actual y diff cuando la herramienta lo permita. El diff localiza diferencias, no decide aceptación. Considerar antialiasing y redondeos; no imponer umbral universal. Justificar tolerancias y máscaras acotadas, sin ocultar controles importantes. Una pequeña diferencia puede ser crítica. Si no hay referencia comparable, declarar limitación; no afirmar pixel-perfect.

## Procedencia

Síntesis de `design-qa`, `visual-regression`, `figma-to-react`, `react-to-figma` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

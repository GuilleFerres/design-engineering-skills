# Contratos de componentes

**Consultar cuando:** se diseñe, amplíe o evalúe un componente reutilizable.

Antes de crear, buscar reutilización, composición o extensión compatible. Distinguir primitivas, compuestos, patrones y dominio; no generalizar sin consumidores reales ni acoplar primitivas a negocio. Definir anatomía, responsabilidad, props públicas, tipos, defaults, eventos, slots/composición, estados controlados o no controlados cuando proceda y restricciones.

Variantes semánticas y tamaños coherentes; separar estado de interacción, negocio y apariencia. Evitar booleanos mutuamente excluyentes y explosión combinatoria. Usar tokens existentes, HTML semántico y patrones accesibles. Comprobar teclado, foco, nombres, callbacks y casos límite. En cambios públicos, inventariar consumidores, preservar defaults y compatibilidad; documentar deprecación y migración antes de retirar contratos. Una similitud visual no demuestra duplicidad.

## Procedencia

Síntesis de `component-create`, `design-system-audit` (versiones originales). No sustituye el procedimiento ni los permisos de la skill.

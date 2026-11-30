# Descubrimiento selectivo de contexto

Consultar si el alcance, las fuentes de verdad o las herramientas no están claros. La profundidad depende del objetivo, no del tamaño del repositorio.

## Contexto mínimo

Identificar objetivo, entregable, objeto exacto (pantalla, componente, biblioteca, versión), restricciones y autorización. Leer instrucciones del proyecto aplicables, como AGENTS.md, si existen. No buscar información que no cambie una decisión ni pedir datos ya disponibles.

| Tarea | Contexto prioritario |
|---|---|
| Captura UI/UX | Imagen, objetivo, usuario, estado y limitaciones visibles |
| Diseño empresarial | Requisitos, roles, datos, acciones, estados y restricciones |
| Figma a código | Frame aprobado, versión, dimensiones, componentes y tokens relevantes |
| Código a Figma | Código, render, destino, bibliotecas y permisos de escritura |
| Auditoría de sistema | Inventario acotado, fuentes, versiones, consumidores y gobernanza |
| Tokens | Origen, destino, modos, alias, formato y fuente de verdad |
| Storybook | Versión instalada, configuración, contrato y providers |
| Validación | Referencia, versión actual, condiciones y cobertura requerida |

## Procedimiento

1. Inspeccionar primero el material aportado; distinguir lo que permite concluir de lo que exige ejecución.
2. Buscar archivos y componentes específicos, ampliar solo ante dependencia justificada. No escanear todo por defecto.
3. Detectar herramientas y capacidades efectivas (lectura, escritura, navegador, pruebas) sin instalar nada automáticamente.
4. Elegir referencias bajo demanda según el escenario; no cargar la biblioteca completa.
5. Registrar fuentes, versiones, supuestos y límites. Si falta una decisión material, preguntar de forma concreta; si no bloquea, declarar el supuesto y continuar.

## Casos de degradación

Sin navegador: análisis estático, no afirmar comportamiento observado. Sin Figma: usar especificaciones aportadas, no inventar nodos ni valores. Sin baseline: preparar plan o captura candidata, no declarar ausencia de regresiones. Sin datos reales autorizados: utilizar fixtures. Sin permisos de escritura: entregar propuesta o diff sin aplicar.

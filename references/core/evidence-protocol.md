# Protocolo de evidencias

Consultar cuando se formula un hallazgo, se compara una referencia o se certifica una comprobación. No sustituye los criterios especializados de cada skill.

## Tipos de evidencia

- Observación directa: captura, inspección del DOM, nodo Figma, reproducción en navegador o dispositivo.
- Evidencia estática: archivo, símbolo, línea, token, configuración o contrato inspeccionado.
- Resultado de prueba: comando, entorno, resultado y artefacto.
- Inferencia: explicación derivada de evidencia; marcarla como probable si la causa no se ha confirmado.
- Requisito: referencia aprobada, criterio de aceptación o estándar aplicable; indicar versión y procedencia.

## Registro mínimo

Identificador de evidencia; fuente y localizador (ruta/línea, URL autorizada, nodo, versión o commit); contexto (estado, tema, idioma, viewport y contenedor cuando proceda); método y pasos reproducibles; resultado observado; limitaciones. Indicar si es emulación o dispositivo real. Una captura aislada no demuestra comportamiento, semántica, cobertura ni accesibilidad completa.

## Comparaciones

Definir esperado y observado por separado. Alinear datos, versión, tema, tamaño, fuentes, entorno y estado cuando sean relevantes. No mezclar la referencia de Figma aprobada con una baseline histórica: resuelven preguntas diferentes. Si no hay comparabilidad, declarar la limitación antes de interpretar diferencias. Las tolerancias deben provenir de criterios aprobados o justificarse con evidencia; no ajustar umbrales para ocultar fallos.

## Métricas

Toda cifra incluye método, unidad, fuente, alcance y denominador cuando corresponda. Diferenciar muestra de población. No extrapolar porcentajes ni convertir inspecciones parciales en puntuaciones globales. Registrar pruebas no ejecutadas, fallidas, omitidas y sus motivos.

## Trazabilidad y cierre

Vincular cada hallazgo a una o más evidencias. Separar síntoma de causa confirmada. Agrupar manifestaciones de una misma causa sin perder los contextos afectados. Tras corregir, repetir condiciones relevantes y conservar evidencia anterior y posterior. No declarar corregido o conforme sin verificación suficiente. La ausencia de evidencia no demuestra ausencia de problemas.

## Privacidad

No incorporar secretos o datos reales de clientes a informes, snapshots ni fixtures. Redactar información sensible, limitar artefactos a lo necesario y usar destinos autorizados. Si la redacción impide comprobar una afirmación, indicarlo.

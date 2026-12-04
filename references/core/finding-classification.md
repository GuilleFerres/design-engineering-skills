# Clasificación común de hallazgos

Consultar para priorizar y presentar auditorías. No sustituye la clasificación normativa WCAG, los estados de sincronización o los resultados de comparación visual específicos.

## Gravedad (impacto del problema)

| Nivel | Criterio orientativo |
|---|---|
| Crítica | Bloqueo de una tarea esencial sin alternativa viable, pérdida grave de datos o riesgo significativo confirmado |
| Alta | Impide o dificulta seriamente una tarea relevante, afecta a muchos consumidores o causa errores importantes |
| Media | Fricción o inconsistencia significativa con alternativa disponible; impacto acotado |
| Baja | Mejora menor, detalle visual o deuda localizada sin pérdida importante de funcionalidad |

Justificar según impacto, alcance, frecuencia y alternativas; no asignar por número de píxeles ni por dificultad de corrección. Un riesgo crítico potencial se comunica como tal, sin presentarlo como confirmado.

## Dimensiones independientes

| Campo | Valores y significado |
|---|---|
| Confianza | Alta: evidencia directa suficiente; media: evidencia parcial consistente; baja: hipótesis o evidencia limitada |
| Verificación | Confirmado: reproducido o demostrado; probable: evidencia parcial; no verificado: no evaluable con lo disponible; no aplicable: fuera del criterio |
| Esfuerzo | Bajo, medio, alto o indeterminado; estimación relativa al contexto, no compromiso de horas |
| Resolución | Pendiente, en curso, corregido (verificado), aceptado (decisión documentada), no aplicable |

El estado de verificación no indica resolución. Un hallazgo confirmado puede estar pendiente. Una desviación aceptada no equivale a conformidad normativa; registrar responsable, alcance y motivo. Si una corrección no se ha probado, mantenerla pendiente de verificación, no corregida.

## Priorización

Ordenar por impacto y riesgo, considerando alcance, dependencia, confianza y esfuerzo. Priorizar investigar hallazgos de impacto alto con evidencia insuficiente. No usar una fórmula universal o puntuación agregada inventada. Evitar duplicar hallazgos por resolución o consumidor si comparten causa; conservar evidencias de cada caso.

## Ficha mínima

ID estable, título, ubicación, esperado (si aplica), observado, evidencia, impacto, gravedad, confianza, verificación, esfuerzo, recomendación, criterio de aceptación y resolución. Añadir campos especializados según la skill: criterio WCAG, token/modo, nodo Figma, baseline, viewport, consumidores o versión. No rellenar campos desconocidos con suposiciones.

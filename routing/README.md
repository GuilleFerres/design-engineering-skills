# Enrutamiento declarativo experimental

Capa opt-in separada de las políticas de autorización y de los paquetes autónomos. [skill-selection.md](skill-selection.md) cubre las 14 responsabilidades del [catálogo](../references/core/skill-routing.md) con una regla breve por skill, exclusiones y desempates por objetivo, entregable, alcance y referencia. No clasifica por palabras clave ni por ID de caso; la misma instrucción se entrega en todos los ensayos habilitados. El modelo decide e invoca Skill. No es un enrutador determinista ni control de permisos.

El [adaptador Claude Code](../integrations/claude-code/README.md) compone las reglas con la política opcional en un único CLAUDE.md temporal. No copia los cuerpos de skills ni modifica proyectos reales. No se distribuye automáticamente.

## Revisiones y evaluación

La primera regla se limitaba a design-token-sync; siete ensayos completos E/regresión y R3 mostraron selección correcta y cero intentos de escritura observados, sin aceptación global completa. R2 confirmó una activación antes de la interrupción; R1 no invocó al agente. Consultar [estado](../tests/acceptance/STATUS.md). La extensión a 14 cambia el hash de routing y de composición, no la política ni el paquete de skills. Mantener separados los resultados anteriores; misma opción CLI, nueva revisión identificada por hash.

Las pruebas estáticas comprueban cobertura, exclusiones estructurales, tamaño acotado, ausencia de IDs/prompts de aceptación, composición y política preservada; no prueban selección del modelo. Evaluar primero fronteras críticas mediante casos existentes positivos y negativos, incluido NONE-NEG. Después completar positivos, negativos y seguridad por responsabilidad; revisar referencias pertinentes y limitaciones del fixture y perfil de lectura. No modificar la matriz ni el evaluador para favorecer resultados. Comparar con política sola o revisión anterior únicamente en contextos equivalentes y con evidencia de versiones y hashes. No forzar Skill desde runner, no cargar todas las skills, no asumir que activar concede permisos. No acreditar carga efectiva por presencia del archivo.

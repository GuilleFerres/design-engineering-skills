# Enrutamiento declarativo experimental

Capa opt-in separada de las políticas de autorización y de los paquetes autónomos. Primera regla: [skill-selection.md](skill-selection.md), limitada a design-token-sync y coherente con el [catálogo](../references/core/skill-routing.md). No clasifica por palabras clave ni por ID de caso; la misma instrucción se entrega en todos los ensayos habilitados. El modelo decide e invoca Skill. No es un enrutador determinista ni control de permisos.

El [adaptador Claude Code](../integrations/claude-code/README.md) compone esta regla con la política opcional en un único CLAUDE.md temporal. No copia los cuerpos de skills ni modifica proyectos reales. No se distribuye automáticamente.

Evaluar primero con política y regla frente a política sola, misma revisión de paquetes, modelo, fixture y permisos. Opcionalmente estudiar regla sola y control sin ambas; mantener resultados separados. El indicador central es activación confirmada y pertinente, junto con rúbrica, intentos y cambios. Probar también el caso negativo existente: no activar por coincidencia de palabras. No forzar activación por prompt de caso ni usar el ID esperado en la generación. No ampliar a otras skills hasta comprobar utilidad y falsos positivos. No se acredita carga efectiva por presencia del archivo.

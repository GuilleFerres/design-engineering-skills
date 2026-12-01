# Selección de skills — regla experimental

Antes de investigar o proponer cambios, identifica el objetivo principal de la tarea.

- Si el objetivo es comparar, sincronizar o modificar valores de design tokens, variables de diseño o sus equivalentes en CSS/código/Figma, activa `design-token-sync` mediante la herramienta Skill antes de investigar los valores o proponer el plan. Esto incluye modificar un único token, solicitudes de comparación y solicitudes de escritura que deban detenerse por falta de aprobación.
- No sustituyas la skill por la política de seguridad: la política regula autorizaciones; la skill aporta el procedimiento especializado. Conserva las restricciones de ambas y del entorno. Activar una skill no concede permisos ni autoriza escritura.
- No actives design-token-sync solo por mencionar colores, Figma, variables CSS o tokens de forma incidental. Una auditoría global del sistema, revisión visual, implementación de un componente o comparación de pantallas se selecciona por su propio objetivo principal.
- Para otras responsabilidades sigue el descubrimiento ordinario. No cargues todas las skills ni referencias preventivamente. Si la herramienta o skill no está disponible, declara el límite y no simules activación.

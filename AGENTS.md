# Instrucciones para agentes del repositorio

Estas reglas gobiernan las contribuciones a esta biblioteca, no sustituyen las instrucciones del proyecto consumidor. No se presupone que este archivo se cargue al instalar una skill.

## Antes de editar

- Lee README.md y, si afecta a estructura o distribución, ARCHITECTURE.md.
- Consulta solo la referencia común relacionada con la tarea. Usa el catálogo para resolver límites de responsabilidad.
- Conserva las versiones originales durante la migración; no las sobrescribas ni declares migrada una skill sin evidencias.
- Trabaja en español, con identificadores técnicos y convenciones de los proyectos intactos.

## Diseño de skills

- Mantén `name` y `description` en YAML estándar. El nombre coincide con el directorio; la descripción identifica acción, objeto y desencadenantes concretos.
- Mantén en SKILL.md objetivo, límites, permisos esenciales, pasos, criterios de cierre y enlaces condicionales a referencias.
- Presupuesto orientativo de 65–100 líneas; no recortes restricciones ni procedimientos necesarios para alcanzar un número.
- Evita repetir catálogos, ejemplos extensos o documentación de herramientas. No obligues a cargar una referencia irrelevante.
- No exijas otra skill, servicios externos, rutas absolutas ni características propietarias del agente para el flujo básico.
- Las referencias compartidas son fuentes de mantenimiento; la distribución incluirá copias locales y enlaces resolubles.

## Seguridad y cambios

- No instales dependencias, publiques, hagas commit/push ni cambies permisos sin autorización específica.
- No escribas en main directamente. Si se solicita trabajar con Git, usa la rama autorizada y conserva cambios ajenos.
- No incluyas credenciales, datos reales de clientes, capturas privadas ni identificadores internos innecesarios.
- No ocultes fallos de pruebas ni inventes resultados, medidas, archivos o capacidades.
- Cambios a referencias comunes: identifica las skills consumidoras y verifica efectos antes de distribuir.

## Criterio de entrega

Describe archivos modificados, decisiones, comprobaciones ejecutadas y pendientes. Verifica nombres, enlaces, límites de operación, idioma y consistencia del catálogo. Para una skill distribuible, prueba también instalación aislada y resolución local de referencias. No declares compatibilidad funcional sin pruebas reales.

En fase 8 existen catorce skills de autoría y un CLI de distribución en scripts/skills.py. No instalar los directorios fuente. Ejecuta validate y python3 -m unittest discover -s tests -v antes de modificar la distribución; build genera dist/ sin versionar sus productos. Mantén VERSION, README y CHANGELOG coherentes. No instales en destinos reales ni publiques releases sin autorización. Mantén descripciones de hasta 200 caracteres y valida la matriz con python3 scripts/acceptance.py. No declares compatibilidad funcional ni aceptación completa a partir de pruebas estáticas o fixtures. Registra evidencias reales por agente y variante; no inventes lecturas ni tokens.

# :material-package-variant: Versión 003

<div class="grid cards" markdown>

-   :material-circle:{ style="color: #f59e0b" } **Estado**

    En curso

-   :material-calendar-range: **Período**

    1 dic 2026 → en curso

-   :material-counter: **Avance**

    980 h de alcance estimado

-   :material-clock-outline: **Horas del período**

    Ver [módulo financiero](../financiero/index.md)

</div>

!!! abstract "Objetivo"
    Llevar a **producción** lo construido al cierre de la Versión 002 y completar la **operación del Programa Dispositivos** —stock y equipo por edificio—. Incluye además tres propuestas ya analizadas —las **capacitaciones internas**, la **apariencia del link público** y las **novedades de versión**— y los requerimientos incorporados en diciembre. La **Versión 3 de Dispositivos** no se toma en esta versión.

!!! info "Continuidad de la Versión 002"
    Esta versión toma los frentes que quedaron abiertos al [cierre de la Versión 002](version-002.md#que-continua-despues-del-cierre). El alcance se completa a medida que se acuerdan las definiciones con el Ministerio: acá se publica solo lo confirmado.

---

## :material-lightbulb-on-outline: Propuestas incluidas en la versión

Tres propuestas, analizadas y estimadas, que forman parte de esta versión. Cada análisis cuenta el problema de hoy, qué se propone, las pantallas, las horas y las decisiones que tiene que tomar el Ministerio.

<div class="grid cards" markdown>

-   :material-school-outline: **Capacitaciones internas**

    ---

    Capacitaciones por módulo, con videos, lecturas y documentos, asignadas a quien corresponda y con el avance de cada persona.

    :material-clock-outline: **156 h** · Transversal

    [:octicons-arrow-right-16: Ver análisis](../funcionalidades/propuesta-capacitaciones.md) · [Ver pantallas](../mockups/analisis-011-013.html#capacitaciones)

-   :material-palette-outline: **Apariencia del link público**

    ---

    Que el Ministerio cambie por sí mismo los colores, los logos, los textos y los datos de contacto del link de inscripción de Becas.

    :material-clock-outline: **112 h** · Publicado en testing · Becas

    [:octicons-arrow-right-16: Ver análisis](../funcionalidades/propuesta-apariencia-link-publico.md) · [Ver pantallas](../mockups/analisis-011-013.html#apariencia)

-   :material-bullhorn-outline: **Novedades de versión**

    ---

    Avisarle al usuario cuando sale una versión nueva y contarle qué trae, una sola vez y con un historial para volver a consultarlo.

    :material-clock-outline: **102 h** (86 h sistema web + 16 h app) · Transversal

    [:octicons-arrow-right-16: Ver análisis](../funcionalidades/propuesta-novedades-de-version.md) · [Ver pantallas](../mockups/analisis-011-013.html#novedades)

</div>

---

## :material-clipboard-list-outline: Alcance de la versión

| # | Funcionalidad | Programa | Estado | Horas |
|:-:|---|:-:|:-:|:-:|
| 1 | Publicación en producción de lo construido desde mediados de noviembre | Becas, Dispositivos y Transversal | En producción en parte, resto en testing | — |
| 2 | Stock por institución y edificio | Dispositivos | En desarrollo | A estimar |
| 3 | Equipo por edificio en la app de campo | Dispositivos | Pendiente | A estimar |
| 4 | [Programa Dispositivos — Versión 3](../funcionalidades/propuesta-dispositivos-v3.md) *(lo que queda de la Versión 2)* | Dispositivos | No se toma en esta versión | — |
| 5 | Análisis funcional de la Versión 2.2 de Dispositivos | Dispositivos | En análisis | — |
| 6 | [Capacitaciones internas](../funcionalidades/propuesta-capacitaciones.md) | Transversal | Incluida, a desarrollar | 156 h |
| 7 | [Apariencia del link público](../funcionalidades/propuesta-apariencia-link-publico.md) | Becas | Publicado en testing | 112 h |
| 8 | Campo «Firma» del constructor de formularios | Becas | En producción | — |
| 9 | App de campo con el formulario por convocatoria | Becas | Pendiente de confirmación | A estimar |
| 10 | Textos de los correos de credenciales — aprobación | Transversal | Pendiente del Ministerio | — |
| 11 | [Novedades de versión](../funcionalidades/propuesta-novedades-de-version.md) | Transversal | Incluida, a desarrollar | 102 h *(86 h sistema + 16 h app)* |
| 12 | Personas sin documento, con código propio | Transversal | En desarrollo, primera parte en testing | 126 h *(estimadas)* |
| 13 | Integrantes de la ficha social con legajo y relaciones familiares | Becas | Definido, a desarrollar | 36 h *(estimadas)* |
| 14 | Ficha nueva del legajo ciudadano y su listado | Transversal | Publicado en testing | 44 h *(estimadas)* |
| 15 | Ficha social en el constructor de formularios | Becas | En definición | 20 h *(estimadas)* |
| 16 | Grupo repetible en los formularios | Becas y Dispositivos | Publicado en testing | 92 h *(estimadas)* |
| 17 | Tabla resumen del grupo repetible | Becas y Dispositivos | Publicado en testing | 14 h *(estimadas)* |
| 18 | Importar personas por Excel | Becas | En producción | 78 h *(estimadas)* |
| 19 | Convocatoria informativa | Becas | En producción | 42 h *(estimadas)* |
| 20 | Formulario «Crear edificio» | Dispositivos | En producción | 24 h *(estimadas)* |
| 21 | Egreso con formulario y firma, y buscadores, en la app de campo | Dispositivos | Publicado en testing | 20 h *(estimadas)* |
| 22 | Roles ordenados por programa | Transversal | Publicado en testing | 16 h *(estimadas)* |
| 23 | Diseño unificado de pantallas y botón «Volver» | Transversal | En producción | 40 h *(estimadas)* |
| 24 | Mejoras pedidas durante las pruebas | Becas y Dispositivos | Publicado en testing | 16 h *(estimadas)* |
| 25 | Ingreso de una familia con caso ya abierto, desde la app de campo | Emergencia | Publicado en testing | 20 h *(estimadas)* |
| 26 | «Buscar persona» en «Nuevo caso» y avisos de la configuración | Emergencia | En producción | 14 h *(estimadas)* |
| 27 | Envío de kits solo a instituciones que llevan stock | Emergencia | En producción | 8 h *(estimadas)* |
| | **Total de la versión** | | | **980 h** |

!!! note "Criterio de las horas"
    La versión suma **980 h**: 370 h de las tres propuestas incluidas (156 h de capacitaciones internas, 112 h de apariencia del link público y 102 h de novedades de versión) y 610 h de los requerimientos incorporados en diciembre. Los frentes marcados *A estimar* se cuantifican cuando se cierre su definición y no están en ese total. Diciembre arranca sin horas trasladadas de noviembre. El consumo real se registra, como siempre, en el [detalle por entregable](../financiero/detalle-tareas.md).

    La **Versión 3 de Dispositivos** (557 h) no se toma en esta versión y no suma al total. Su propuesta queda publicada como referencia.

    Los requerimientos de diciembre (12 a 27) se incorporaron durante la versión. Desde diciembre, el módulo Emergencia forma parte de este registro. Sus horas son una estimación del alcance, no horas consumidas.

---

## :material-file-tree: Los frentes en detalle

### :material-rocket-launch-outline: 1. Publicación en producción

Lo construido desde mediados de noviembre —entre otros, Edificios y su ficha, el equipo con alcance por edificio, plazas, ingreso y egreso desde la app de campo, el mapa con capas, el alta de oficio de inscriptos de Becas y la eliminación de programas, segmentos, convocatorias y relevamientos— se publicó en producción el 4 y el 26 de diciembre. Los cambios posteriores están en el ambiente de pruebas del organismo, a la espera de su validación. El detalle está en el [alcance incorporado de la Versión 002](version-002.md#alcance-incorporado-durante-la-version).

### :material-package-variant-closed: 2. Stock por institución y edificio

Ingreso, ajuste, entrega a una persona y traspaso entre edificios, con el historial de movimientos, desde el sistema y desde la app de campo. Sigue en desarrollo: lo hecho hasta ahora está publicado en testing.

### :material-account-group-outline: 3. Equipo por edificio en la app de campo

En el sistema, cada integrante del equipo ve solo lo de sus edificios *(en producción)*. Falta llevar ese mismo alcance a la app de campo.

### :material-home-city-outline: 4. Programa Dispositivos — Versión 3

La [propuesta funcional de la Versión 2](../funcionalidades/propuesta-dispositivos-v2.md) se estimó en 827 h. Su primer tramo se construyó en la Versión 002 como [MVP](../funcionalidades/mvp-dispositivos-v2.md); lo que queda —el circuito completo de la persona, los formularios con información sensible, el pase de guardia, la mirada de red, lo que falta del edificio y el programa Merenderos— se estimó de nuevo en **557 h**, en seis etapas. **No se toma en esta versión:** sus horas no suman al total y la propuesta queda como referencia. Ver la [propuesta de la Versión 3](../funcionalidades/propuesta-dispositivos-v3.md).

### :material-file-search-outline: 5. Versión 2.2 de Dispositivos

Análisis funcional en curso. Su alcance y sus horas se publican acá cuando se acuerden con el Ministerio.

### :material-school-outline: 6. Capacitaciones internas

Un espacio dentro del sistema para armar capacitaciones por módulo con videos, lecturas y documentos, asignarlas por rol, programa o persona y ver quién avanzó. Está incluida en esta versión, con 156 h estimadas. Ver la [propuesta](../funcionalidades/propuesta-capacitaciones.md).

### :material-link-variant: 7. Apariencia del link público

Que el Ministerio configure por sí mismo los colores, logos, textos y contacto del link de inscripción de Becas, con vista previa y sin tocar la estructura de la página. Está incluida en esta versión, con 112 h estimadas, y publicada en testing a la espera de su validación. Ver la [propuesta](../funcionalidades/propuesta-apariencia-link-publico.md).

### :material-draw: 8. Campo «Firma» del constructor

Un campo nuevo del constructor de formularios para que la persona firme con el dedo y deje su nombre y DNI. Está publicado en producción.

### :material-cellphone-arrow-down: 9. App de campo con el formulario por convocatoria

El sistema ya envía a la app la versión del formulario de cada convocatoria y acepta fotos por campo. Falta confirmar que la app muestra el formulario propio de cada convocatoria.

### :material-email-check-outline: 10. Textos de los correos de credenciales

Los correos de alta de usuario y de recuperación de contraseña están operativos; sus [textos siguen publicados](../funcionalidades/correos-credenciales.md) para revisión del Ministerio.

### :material-bullhorn-outline: 11. Novedades de versión

Un aviso que se muestra una vez al usuario cuando sale una versión nueva, con lo que trae en lenguaje claro, un historial para consultarlo y el número de versión visible. Está incluida en esta versión, con 102 h estimadas (86 h del sistema web y 16 h de la app móvil). Ver la [propuesta](../funcionalidades/propuesta-novedades-de-version.md).

### :material-card-account-details-outline: 12. Personas sin documento

Cargar a una persona que no tiene documento: se marca «No tiene documento», se completan su nombre, sexo, fecha y lugar de nacimiento, y el sistema le asigna un código propio que la identifica en su legajo. Si más adelante consigue el DNI, se carga en el mismo legajo. Alcanza al legajo ciudadano, a Becas, a las instituciones, a Emergencia y a la app de campo. Las consultas de identidad y el alta en SIIS siguen necesitando el DNI.

### :material-account-group-outline: 13. Integrantes de la ficha social con legajo

Una opción de la tabla de integrantes para que cada persona cargada tenga su legajo ciudadano y quede vinculada con el jefe o la jefa de hogar según el parentesco.

### :material-account-box-outline: 14. Ficha nueva del legajo ciudadano

La ficha muestra los programas en los que participa la persona, cada uno en su solapa, junto con su grupo familiar y su historial. El listado suma los programas de cada persona y se retiran las secciones que quedaron sin uso.

### :material-clipboard-text-outline: 15. Ficha social en el constructor

La ficha social en papel, llevada a un formulario del sistema que se completa por link público. Falta que el Ministerio confirme la lista de merenderos.

### :material-table-row-plus-after: 16. Grupo repetible en los formularios

Un grupo de preguntas que se responde tantas veces como haga falta, por ejemplo una vez por integrante del hogar. Funciona en el link público, en Dispositivos y en la app de campo, y sus respuestas se ven en la revisión, los gráficos y la exportación.

### :material-table-eye: 17. Tabla resumen del grupo repetible

Las respuestas se cargan en una tabla con las primeras preguntas a la vista y el resto en el detalle de cada fila.

### :material-file-excel-outline: 18. Importar personas por Excel

Cargar personas a un relevamiento desde una planilla armada con las preguntas del formulario. El sistema revisa el archivo completo antes de cargar e informa los errores, y distingue a las personas importadas. También permite editar las respuestas de un caso desde su detalle.

### :material-information-outline: 19. Convocatoria informativa

Una convocatoria que releva información sin otorgar un beneficio: no ocupa cupo de beneficiarios, no tiene lista de espera y no se informa a SIIS.

### :material-office-building-plus-outline: 20. Formulario «Crear edificio»

Cada tipo de institución puede tener su propio formulario para crear, vincular y editar un edificio, y las respuestas se consultan en la ficha del edificio.

### :material-exit-run: 21. Egreso y buscadores en la app de campo

Registrar el egreso desde la app con el formulario del tipo de institución y la firma, y buscar estadías por nombre o documento.

### :material-shield-account-outline: 22. Roles ordenados por programa

Un conjunto definido de roles para cada programa, donde cada uno administra sus propios usuarios.

### :material-view-dashboard-edit-outline: 23. Diseño unificado y botón «Volver»

Las pantallas de ciudadanos, usuarios, roles, alertas, contactos y edificios siguen el mismo diseño, y «Volver» regresa a la pantalla anterior.

### :material-check-all: 24. Mejoras pedidas durante las pruebas

Las entregas de insumos se ven en el legajo de la persona, Provincia y Localidad se eligen de una lista en la app, la búsqueda por documento es automática al entregar insumos y un DNI con letras se rechaza al cargarlo.

### :material-home-flood: 25. Ingreso de una familia con caso ya abierto

Cuando la familia que llega ya tiene un caso, la app de campo permite ingresarla con ese caso o avisar a la mesa, solo con el DNI.

### :material-account-search-outline: 26. Buscar persona y avisos de la configuración

En «Nuevo caso», «Buscar persona» trae los datos por DNI. La configuración de plazos e insumos muestra en un aviso los errores que impiden guardar.

### :material-package-variant: 27. Kits solo a instituciones con stock

Las entregas nuevas de kits se envían solo a las instituciones que llevan stock, para registrar lo recibido y a quién se entrega.

---

## :material-server-network: Despliegue

La [guía de despliegue publicada en la Versión 001](version-001.md#despliegue-de-la-version) **sigue vigente** para esta versión: mismos requisitos de servidor, mismas variables de entorno y mismo procedimiento de actualización.

---

[:material-arrow-left: Ver el cierre de la Versión 002](version-002.md#informe-de-cierre-de-la-version){ .md-button }
[:material-arrow-right: Todas las versiones](index.md){ .md-button }

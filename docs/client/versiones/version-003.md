# :material-package-variant: Versión 003

<div class="grid cards" markdown>

-   :material-circle:{ style="color: #f59e0b" } **Estado**

    En curso

-   :material-calendar-range: **Período**

    1 dic 2026 → en curso

-   :material-counter: **Avance**

    Alcance en definición con el Ministerio

-   :material-clock-outline: **Horas del período**

    Ver [módulo financiero](../financiero/index.md)

</div>

!!! abstract "Objetivo"
    Llevar a **producción** lo construido al cierre de la Versión 002 y completar la **operación del Programa Dispositivos** —stock y equipo por edificio, y lo que queda de la Versión 2, propuesto como **Versión 3**, cuando el Ministerio lo apruebe—. En paralelo, el Ministerio tiene para aprobar cuatro propuestas: la **Versión 3 de Dispositivos**, las **capacitaciones internas**, la **apariencia del link público** y las **novedades de versión**.

!!! info "Continuidad de la Versión 002"
    Esta versión toma los frentes que quedaron abiertos al [cierre de la Versión 002](version-002.md#que-continua-despues-del-cierre). El alcance se completa a medida que se acuerdan las definiciones con el Ministerio: acá se publica solo lo confirmado.

---

## :material-lightbulb-on-outline: Propuestas analizadas, a aprobar

Cuatro propuestas, analizadas y estimadas, que el Ministerio tiene para aprobar. Cada análisis cuenta el problema de hoy, qué se propone, las pantallas, las horas y las decisiones que tiene que tomar el Ministerio.

<div class="grid cards" markdown>

-   :material-school-outline: **Capacitaciones internas**

    ---

    Capacitaciones por módulo, con videos, lecturas y documentos, asignadas a quien corresponda y con el avance de cada persona.

    :material-clock-outline: **156 h** a aprobar · Transversal

    [:octicons-arrow-right-16: Ver análisis](../funcionalidades/propuesta-capacitaciones.md) · [Ver pantallas](../mockups/analisis-011-013.html#capacitaciones)

-   :material-palette-outline: **Apariencia del link público**

    ---

    Que el Ministerio cambie por sí mismo los colores, los logos, los textos y los datos de contacto del link de inscripción de Becas.

    :material-clock-outline: **112 h** a aprobar · Becas

    [:octicons-arrow-right-16: Ver análisis](../funcionalidades/propuesta-apariencia-link-publico.md) · [Ver pantallas](../mockups/analisis-011-013.html#apariencia)

-   :material-bullhorn-outline: **Novedades de versión**

    ---

    Avisarle al usuario cuando sale una versión nueva y contarle qué trae, una sola vez y con un historial para volver a consultarlo.

    :material-clock-outline: **102 h** a aprobar (86 h sistema web + 16 h app) · Transversal

    [:octicons-arrow-right-16: Ver análisis](../funcionalidades/propuesta-novedades-de-version.md) · [Ver pantallas](../mockups/analisis-011-013.html#novedades)

-   :material-home-city-outline: **Programa Dispositivos — Versión 3**

    ---

    Lo que la Versión 2 definió y el MVP no construyó: el circuito completo de la persona, los formularios con información sensible, el pase de guardia, la mirada de red, lo que falta del edificio y el programa Merenderos.

    :material-clock-outline: **557 h** a aprobar (seis etapas que se aprueban por separado) · Dispositivos

    [:octicons-arrow-right-16: Ver análisis](../funcionalidades/propuesta-dispositivos-v3.md) · [Ver pantallas](../mockups/dispositivos-v3/v3/index.html)

</div>

---

## :material-clipboard-list-outline: Alcance de la versión

| # | Funcionalidad | Programa | Estado | Hs aprobadas |
|:-:|---|:-:|:-:|:-:|
| 1 | Publicación en producción de lo construido desde mediados de noviembre | Becas, Dispositivos y Transversal | Publicado en testing, a validar | — |
| 2 | Stock por institución y edificio | Dispositivos | En desarrollo | A estimar |
| 3 | Equipo por edificio en la app de campo | Dispositivos | Pendiente | A estimar |
| 4 | [Programa Dispositivos — Versión 3](../funcionalidades/propuesta-dispositivos-v3.md) *(lo que queda de la Versión 2)* | Dispositivos | Propuesta, a aprobar | 557 h *(a aprobar, en seis etapas)* |
| 5 | Análisis funcional de la Versión 2.2 de Dispositivos | Dispositivos | En análisis | — |
| 6 | [Capacitaciones internas](../funcionalidades/propuesta-capacitaciones.md) | Transversal | Propuesta, a aprobar | 156 h *(a aprobar)* |
| 7 | [Apariencia del link público](../funcionalidades/propuesta-apariencia-link-publico.md) | Becas | Propuesta, a aprobar | 112 h *(a aprobar)* |
| 8 | Campo «Firma» del constructor de formularios | Becas | Publicado en testing | — |
| 9 | App de campo con el formulario por convocatoria | Becas | Pendiente de confirmación | A estimar |
| 10 | Textos de los correos de credenciales — aprobación | Transversal | Pendiente del Ministerio | — |
| 11 | [Novedades de versión](../funcionalidades/propuesta-novedades-de-version.md) | Transversal | Propuesta, a aprobar | 102 h *(a aprobar: 86 h sistema + 16 h app)* |
| 12 | Personas sin documento, con código propio | Transversal | En desarrollo | 94 h *(estimadas)* |
| 13 | Integrantes de la ficha social con legajo y relaciones familiares | Becas | Definido, a desarrollar | 36 h *(estimadas)* |
| 14 | Ficha nueva del legajo ciudadano y su listado | Transversal | En desarrollo | 44 h *(estimadas)* |
| 15 | Ficha social en el constructor de formularios | Becas | En definición | 20 h *(estimadas)* |
| 16 | Grupo repetible en los formularios | Becas y Dispositivos | Publicado en testing | 92 h *(estimadas)* |
| 17 | Tabla resumen del grupo repetible | Becas y Dispositivos | Publicado en testing | 14 h *(estimadas)* |
| 18 | Importar personas por Excel | Becas | Publicado en testing | 78 h *(estimadas)* |
| 19 | Convocatoria informativa | Becas | Publicado en testing | 42 h *(estimadas)* |
| 20 | Formulario «Crear edificio» | Dispositivos | Publicado en testing | 24 h *(estimadas)* |
| 21 | Egreso con formulario y firma, y buscadores, en la app de campo | Dispositivos | Publicado en testing | 20 h *(estimadas)* |
| 22 | Roles ordenados por programa | Transversal | Publicado en testing | 16 h *(estimadas)* |
| 23 | Diseño unificado de pantallas y botón «Volver» | Transversal | Publicado en testing | 40 h *(estimadas)* |
| 24 | Mejoras pedidas durante las pruebas | Becas y Dispositivos | Publicado en testing | 16 h *(estimadas)* |

!!! note "Criterio de las horas"
    Las cuatro propuestas suman **927 h** a aprobar: 557 h de la Versión 3 de Dispositivos, 156 h de capacitaciones internas, 112 h de apariencia del link público y 102 h de novedades de versión. Cada una se construye recién cuando el Ministerio la apruebe. La Versión 3 reemplaza a las 827 h de la Versión 2 completa: es lo que quedó de ella después del MVP, estimado de nuevo, y no se suma a esa cifra. Los frentes marcados *A estimar* se cuantifican cuando se cierre su definición. Diciembre arranca sin horas trasladadas de noviembre. El consumo real se registra, como siempre, en el [detalle por entregable](../financiero/detalle-tareas.md).

    Los requerimientos 12 a 24 se incorporaron durante diciembre y suman **536 h estimadas**: 194 h de los cuatro que están en desarrollo o en definición (12 a 15) y 342 h de los nueve ya publicados en testing (16 a 24). Son una estimación del alcance, no horas consumidas, y no están incluidas en las 927 h de las propuestas.

---

## :material-file-tree: Los frentes en detalle

### :material-rocket-launch-outline: 1. Publicación en producción

Lo construido desde mediados de noviembre —entre otros, Edificios y su ficha, el equipo con alcance por edificio, plazas, ingreso y egreso desde la app de campo, el mapa con capas, el alta de oficio de inscriptos de Becas y la eliminación de programas, segmentos, convocatorias y relevamientos— está publicado en el ambiente de pruebas del organismo. Pasa a producción una vez que el Ministerio lo valide allí. El detalle está en el [alcance incorporado de la Versión 002](version-002.md#alcance-incorporado-durante-la-version).

### :material-package-variant-closed: 2. Stock por institución y edificio

Ingreso, ajuste, entrega a una persona y traspaso entre edificios, con el historial de movimientos, desde el sistema y desde la app de campo. Sigue en desarrollo: lo hecho hasta ahora está publicado en testing.

### :material-account-group-outline: 3. Equipo por edificio en la app de campo

En el sistema, cada integrante del equipo ve solo lo de sus edificios *(publicado en testing)*. Falta llevar ese mismo alcance a la app de campo.

### :material-home-city-outline: 4. Programa Dispositivos — Versión 3

La [propuesta funcional de la Versión 2](../funcionalidades/propuesta-dispositivos-v2.md) se estimó en 827 h. Su primer tramo se construyó en la Versión 002 como [MVP](../funcionalidades/mvp-dispositivos-v2.md); lo que queda —el circuito completo de la persona, los formularios con información sensible, el pase de guardia, la mirada de red, lo que falta del edificio y el programa Merenderos— se estimó de nuevo en **557 h**, en seis etapas que se aprueban por separado. No se construye hasta su aprobación. Ver la [propuesta de la Versión 3](../funcionalidades/propuesta-dispositivos-v3.md).

### :material-file-search-outline: 5. Versión 2.2 de Dispositivos

Análisis funcional en curso. Su alcance y sus horas se publican acá cuando se acuerden con el Ministerio.

### :material-school-outline: 6. Capacitaciones internas

Un espacio dentro del sistema para armar capacitaciones por módulo con videos, lecturas y documentos, asignarlas por rol, programa o persona y ver quién avanzó. Está estimada en 156 h y a la espera de la aprobación del Ministerio. Ver la [propuesta](../funcionalidades/propuesta-capacitaciones.md).

### :material-link-variant: 7. Apariencia del link público

Que el Ministerio configure por sí mismo los colores, logos, textos y contacto del link de inscripción de Becas, con vista previa y sin tocar la estructura de la página. Está estimada en 112 h y a la espera de la aprobación del Ministerio. Ver la [propuesta](../funcionalidades/propuesta-apariencia-link-publico.md).

### :material-draw: 8. Campo «Firma» del constructor

Un campo nuevo del constructor de formularios para que la persona firme con el dedo y deje su nombre y DNI. Está publicado en testing, a la espera de su validación.

### :material-cellphone-arrow-down: 9. App de campo con el formulario por convocatoria

El sistema ya envía a la app la versión del formulario de cada convocatoria y acepta fotos por campo. Falta confirmar que la app muestra el formulario propio de cada convocatoria.

### :material-email-check-outline: 10. Textos de los correos de credenciales

Los correos de alta de usuario y de recuperación de contraseña están operativos; sus [textos siguen publicados](../funcionalidades/correos-credenciales.md) para revisión del Ministerio.

### :material-bullhorn-outline: 11. Novedades de versión

Un aviso que se muestra una vez al usuario cuando sale una versión nueva, con lo que trae en lenguaje claro, un historial para consultarlo y el número de versión visible. Está estimada en 102 h (86 h del sistema web y 16 h de la app móvil) y a la espera de la aprobación del Ministerio. Ver la [propuesta](../funcionalidades/propuesta-novedades-de-version.md).

### :material-card-account-details-outline: 12. Personas sin documento

Cargar a una persona que no tiene documento: se marca «No tiene documento», se completan su nombre, sexo, fecha y lugar de nacimiento, y el sistema le asigna un código propio que la identifica en su legajo. Si más adelante consigue el DNI, se carga en el mismo legajo. Alcanza al legajo ciudadano, a Becas, a las instituciones y a la app de campo. Las consultas de identidad y el alta en SIIS siguen necesitando el DNI.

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

---

## :material-server-network: Despliegue

La [guía de despliegue publicada en la Versión 001](version-001.md#despliegue-de-la-version) **sigue vigente** para esta versión: mismos requisitos de servidor, mismas variables de entorno y mismo procedimiento de actualización.

---

[:material-arrow-left: Ver el cierre de la Versión 002](version-002.md#informe-de-cierre-de-la-version){ .md-button }
[:material-arrow-right: Todas las versiones](index.md){ .md-button }

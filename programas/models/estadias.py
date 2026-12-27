"""Estadías, reservas de plaza y sus movimientos."""

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.models import TimeStamped
from legajos.models import Ciudadano
from programas.models.dispositivos import Dispositivo, Plaza


class MotivoEgreso(TimeStamped):
    """Catálogo de motivos de egreso de una estadía (MVP v2, etapa 2 · #691).

    Lo administra el Ministerio desde el admin de Django: ampliar la lista, renombrar un
    motivo o darlo de baja no toca código. Los motivos **no se borran**: una estadía
    egresada los apunta con `PROTECT` y el historial no puede perder su razón, así que
    sacar uno de circulación es `activo=False`. Las opciones concretas las define el
    Ministerio; la migración solo siembra las que el mockup nombra.
    """

    codigo = models.SlugField(max_length=50, unique=True, verbose_name="Código")
    nombre = models.CharField(max_length=200, unique=True, verbose_name="Nombre")
    orden = models.PositiveSmallIntegerField(default=0, verbose_name="Orden")
    activo = models.BooleanField(default=True, db_index=True, verbose_name="Activo")

    class Meta:
        verbose_name = "Motivo de egreso"
        verbose_name_plural = "Motivos de egreso"
        ordering = ["orden", "nombre"]

    def __str__(self):
        return self.nombre


class EstadiaQuerySet(models.QuerySet):
    """Las dos preguntas que el resto del circuito le hace a la estadía."""

    def activas(self):
        return self.filter(estado=Estadia.Estado.ACTIVA)

    def de_la_red(self, clave_alojamiento):
        """La estadía abierta de una persona, mire quien mire. Ver `Estadia.clave_alojamiento`."""

        return self.filter(clave_alojamiento=clave_alojamiento)


class Estadia(TimeStamped):
    """La permanencia de una persona en un dispositivo (MVP v2, etapa 2 · #689).

    Reemplaza el circuito de estadías de la versión 1. Guarda lo que alguien decide
    —quién, dónde, en qué plaza, desde cuándo y hasta cuándo— y nada derivado:
    las cifras de ocupación las calcula `programas.services.ocupacion`, que es el único origen.

    La clave de alojamiento
    -----------------------

    `clave_alojamiento` es el mecanismo que permite preguntar si una persona ya está
    alojada **en cualquier dispositivo de la red**, no solo en el que se está cargando
    (criterio DIS-02 del mapeo del mockup). Vale `CIU-<id del ciudadano>` mientras la
    estadía está abierta y **`NULL` apenas egresa**, con un `UniqueConstraint` **sin
    `condition`** encima.

    Por qué así y no con un constraint condicional, que es lo que se escribiría primero:
    `UniqueConstraint(fields=["ciudadano"], condition=Q(estado="ACTIVA"))` **Django lo
    ignora en MySQL y en MariaDB**, los dos motores del proyecto. No falla, no avisa:
    `BaseDatabaseSchemaEditor._create_unique_sql` devuelve `None` cuando hay `condition`
    y `features.supports_partial_indexes` es `False`, que es el caso de MySQL. El
    constraint pasa los tests en SQLite —que sí soporta índices parciales— y **no existe
    en producción**. Con una columna anulable y un UNIQUE común la garantía es real en
    los tres motores, porque los tres tratan los `NULL` como distintos entre sí: todas
    las estadías cerradas conviven y solo puede haber una abierta por persona.

    Es un dato, no una consulta: el motor rechaza el segundo alojamiento aunque dos
    operadores de dos instituciones distintas lo intenten en el mismo milisegundo, sin
    que ninguno pueda ver al otro.

    La exclusión por plaza, en cambio, **no** tiene constraint: sale de bloquear la fila
    de la plaza con `select_for_update()` dentro de `transaction.atomic()`, y la hace
    `programas.services.estadias`. Es la misma regla por el mismo motivo, resuelta donde
    la base no llega: «una estadía activa por plaza» también se escribiría con
    `condition=` y tampoco existiría.
    """

    class Estado(models.TextChoices):
        ACTIVA = "ACTIVA", "Activa"
        EGRESADA = "EGRESADA", "Egresada"

    #: Prefijo de la clave: la columna no es un número de ciudadano, es una clave opaca.
    PREFIJO_CLAVE = "CIU"

    ciudadano = models.ForeignKey(
        Ciudadano,
        on_delete=models.PROTECT,
        related_name="estadias",
        verbose_name="Persona",
    )
    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.PROTECT,
        related_name="estadias",
        verbose_name="Dispositivo",
    )
    # Anulable porque hay tipos que no manejan plaza identificable: la exigencia la pone
    # `TipoDispositivo.plaza_obligatoria_al_ingresar`, no el esquema.
    plaza = models.ForeignKey(
        Plaza,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="estadias",
        verbose_name="Plaza",
    )
    fecha_ingreso = models.DateTimeField(verbose_name="Fecha de ingreso")
    fecha_egreso = models.DateTimeField(null=True, blank=True, verbose_name="Fecha de egreso")
    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.ACTIVA,
        verbose_name="Estado",
    )
    # `editable=False`: la deriva el servicio de ingreso y la suelta el de egreso. Que un
    # formulario la pudiera tipear convertiría la garantía de la red en un campo más.
    clave_alojamiento = models.CharField(
        max_length=32,
        null=True,
        blank=True,
        editable=False,
        verbose_name="Clave de alojamiento",
    )
    # El motivo es `motivo`, tomado del catálogo. Este texto conserva el nombre de la
    # columna para no renombrar sobre una tabla que otra rama ya crea, pero lo que guarda
    # son las observaciones libres que acompañan al egreso.
    motivo_egreso = models.TextField(blank=True, verbose_name="Observaciones del egreso")
    motivo = models.ForeignKey(
        MotivoEgreso,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="estadias",
        verbose_name="Motivo del egreso",
    )
    destino_egreso = models.CharField(
        max_length=200,
        blank=True,
        default="",
        db_default="",
        verbose_name="Destino del egreso",
    )
    pertenencias_devueltas = models.BooleanField(
        default=False,
        db_default=False,
        verbose_name="Pertenencias devueltas y firmadas",
    )
    ingresada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="estadias_ingresadas",
        verbose_name="Registró el ingreso",
    )
    egresada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="estadias_egresadas",
        verbose_name="Registró el egreso",
    )

    objects = EstadiaQuerySet.as_manager()

    class Meta:
        verbose_name = "Estadía"
        verbose_name_plural = "Estadías"
        ordering = ["-fecha_ingreso", "-id"]
        constraints = [
            # Sin `condition=`, a propósito: ver el docstring de la clase. Esta es la
            # única garantía de la verificación en toda la red que existe de verdad en
            # MySQL y en MariaDB.
            models.UniqueConstraint(fields=["clave_alojamiento"], name="estadia_clave_alojamiento_unica"),
            models.CheckConstraint(
                condition=models.Q(fecha_egreso__isnull=True) | models.Q(fecha_egreso__gte=models.F("fecha_ingreso")),
                name="estadia_egreso_no_anterior_al_ingreso",
            ),
            # Lo que mantiene honesta a la clave: abierta ⇒ con clave y sin egreso;
            # cerrada ⇒ con egreso y sin clave. Sin esto, soltar la clave sin cerrar la
            # estadía dejaría a la persona alojada e invisible para la red.
            models.CheckConstraint(
                condition=models.Q(estado="ACTIVA", fecha_egreso__isnull=True, clave_alojamiento__isnull=False)
                | models.Q(estado="EGRESADA", fecha_egreso__isnull=False, clave_alojamiento__isnull=True),
                name="estadia_estado_coherente_con_la_clave",
            ),
        ]
        indexes = [
            models.Index(fields=["dispositivo", "estado"]),
            models.Index(fields=["ciudadano", "estado"]),
            # El que usa el servicio de ocupación para contar las ocupadas por sector.
            models.Index(fields=["plaza", "estado"]),
            # El ritmo de ingresos y egresos de las últimas 6 h (E8; el tablero de Dispositivos mide
            # sus 14 días con las mismas columnas): `fecha_ingreso >= x OR fecha_egreso >= x`.
            models.Index(fields=["fecha_ingreso"], name="estadia_fecha_ingreso_idx"),
            models.Index(fields=["fecha_egreso"], name="estadia_fecha_egreso_idx"),
        ]

    def __str__(self):
        return f"{self.ciudadano.nombre_completo} · {self.dispositivo.nombre}"

    @classmethod
    def clave_para(cls, ciudadano):
        """La clave de alojamiento de una persona. Única función que la arma."""

        pk = getattr(ciudadano, "pk", ciudadano)
        if pk is None:
            raise ValueError("Una persona sin guardar no tiene clave de alojamiento.")
        return f"{cls.PREFIJO_CLAVE}-{pk}"

    @property
    def activa(self):
        return self.estado == self.Estado.ACTIVA

    def permanencia(self, momento=None):
        """Cuánto lleva —o llevó— la persona alojada. **Se calcula, no se carga** (#694).

        Va del ingreso al egreso, o hasta `momento` (por omisión, ahora) si la estadía
        sigue abierta. Sale de las mismas dos fechas que escriben los movimientos de
        ingreso y de egreso —los servicios los graban con esos instantes exactos—, así
        que la permanencia y la línea de tiempo no pueden decir cosas distintas.
        """

        hasta = self.fecha_egreso or momento or timezone.now()
        return hasta - self.fecha_ingreso

    def dias_de_permanencia(self, momento=None):
        """Días **de calendario** en la hora local: del 03/09 a las 19:40 al 08/09 son 5.

        Se cuenta en Python con `localtime`, nunca con un `Trunc*` en la base: sobre un
        `DateTimeField` Django lo traduce a `CONVERT_TZ`, y en ECOM —sin tablas de zona
        horaria— devuelve `NULL` y rompe solo en producción.
        """

        hasta = self.fecha_egreso or momento or timezone.now()
        return (timezone.localtime(hasta).date() - timezone.localtime(self.fecha_ingreso).date()).days

    def clean(self):
        super().clean()
        if self.fecha_ingreso and self.fecha_egreso and self.fecha_egreso < self.fecha_ingreso:
            raise ValidationError({"fecha_egreso": "El egreso no puede ser anterior al ingreso."})
        if self.activa:
            if self.fecha_egreso:
                raise ValidationError({"fecha_egreso": "Una estadía activa no tiene fecha de egreso."})
            if not self.clave_alojamiento:
                raise ValidationError({"clave_alojamiento": "Una estadía activa necesita su clave de alojamiento."})
        else:
            if not self.fecha_egreso:
                raise ValidationError({"fecha_egreso": "Una estadía cerrada necesita su fecha de egreso."})
            if self.clave_alojamiento:
                raise ValidationError({"clave_alojamiento": "Una estadía cerrada suelta la clave de alojamiento."})
        if self.ciudadano_id and self.clave_alojamiento:
            if self.clave_alojamiento != self.clave_para(self.ciudadano_id):
                raise ValidationError({"clave_alojamiento": "La clave no corresponde a la persona de la estadía."})
        if self.plaza_id:
            if self.dispositivo_id and self.plaza.sector.dispositivo_id != self.dispositivo_id:
                raise ValidationError({"plaza": "La plaza tiene que ser del dispositivo de la estadía."})
            if self.activa and self.plaza.estado == Plaza.Estado.FUERA_SERVICIO:
                raise ValidationError({"plaza": "No se puede alojar en una plaza fuera de servicio."})
        elif self.activa and self.dispositivo_id and self.dispositivo.tipo.plaza_obligatoria_al_ingresar:
            raise ValidationError({"plaza": "Este tipo de dispositivo exige asignar una plaza al ingresar."})


class ReservaPlazaQuerySet(models.QuerySet):
    def vigentes(self, momento=None):
        """Las que sacan la plaza de la disponibilidad: ni futuras, ni vencidas, ni resueltas.

        La vigencia se evalúa **por tiempo**, no por un estado que alguien tenga que ir a
        apagar: una reserva con `hasta` pasado deja de contar sola, sin cron. La
        comparación es de instante contra instante y **no lleva ningún `Trunc*`**, que
        sobre un `DateTimeField` Django traduce a `CONVERT_TZ` y en ECOM —sin tablas de
        zona horaria— devuelve `NULL` y rompe solo en producción.
        """

        momento = momento or timezone.now()
        return self.filter(estado=ReservaPlaza.Estado.VIGENTE, desde__lte=momento).filter(
            models.Q(hasta__isnull=True) | models.Q(hasta__gte=momento)
        )

    def abiertas(self):
        """Las **sin resolver**: ``VIGENTE``, venzan o no. ¿Queda algo que liberar?

        No depende del vencimiento: una reserva con el ``hasta`` pasado que nadie liberó sigue
        abierta. Es el caso de la alerta «Préstamo vencido sin liberar» de P4: la plaza ya
        cuenta como disponible y la reserva sigue ahí, así que el mapa necesita esta lectura y
        no la de `vigentes()`.
        """

        return self.filter(estado=ReservaPlaza.Estado.VIGENTE)

    def que_toman(self, momento=None):
        """Las que toman la plaza **desde ahora**: las abiertas que todavía no terminaron.

        No es `vigentes()`: esa mira un instante (¿cuenta hoy en el mapa?) y descarta las que
        todavía no empezaron. Acá la pregunta es «¿puedo dar esta plaza?», un intervalo que
        arranca ahora y no termina: una reserva con `desde` dentro de una hora no cuenta hoy,
        pero si se aloja a alguien encima, al llegar su `desde` la plaza queda ocupada **y**
        reservada (MAJOR 2 de la revisión de #802). Solo la libera haber **terminado**:
        resuelta o con `hasta` pasado.
        """

        momento = momento or timezone.now()
        return self.abiertas().filter(models.Q(hasta__isnull=True) | models.Q(hasta__gte=momento))


class ReservaPlaza(TimeStamped):
    """Una plaza tomada sin que haya nadie alojado todavía (MVP v2, etapa 2 · #689).

    Es la entidad que faltaba para que el mapa de plazas pueda derivar sus cinco estados:
    sin ella, **RESERVADA** —la plaza que se guarda para el primero de la lista de
    espera— y **PRESTADA** —la cesión de 12 o 24 h— no tienen de dónde salir, y el
    servicio de ocupación se queda con un hueco.

    No es una estadía y no se la puede modelar como tal: no hay nadie adentro, y el
    préstamo ni siquiera termina en un alojamiento en esta institución.

    La exclusión con la estadía —que una plaza no esté ocupada y reservada a la vez— la
    sostiene `programas.services.estadias` bloqueando la fila de la plaza, no un
    constraint: ver el docstring de `Estadia`.
    """

    class Tipo(models.TextChoices):
        RESERVA = "RESERVA", "Reserva"
        PRESTAMO = "PRESTAMO", "Préstamo"

    class Estado(models.TextChoices):
        VIGENTE = "VIGENTE", "Vigente"
        CONSUMIDA = "CONSUMIDA", "Consumida"
        LIBERADA = "LIBERADA", "Liberada"

    plaza = models.ForeignKey(
        Plaza,
        on_delete=models.PROTECT,
        related_name="reservas",
        verbose_name="Plaza",
    )
    ciudadano = models.ForeignKey(
        Ciudadano,
        on_delete=models.PROTECT,
        related_name="reservas_de_plaza",
        verbose_name="Persona",
    )
    tipo = models.CharField(
        max_length=10,
        choices=Tipo.choices,
        default=Tipo.RESERVA,
        verbose_name="Tipo",
    )
    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.VIGENTE,
        verbose_name="Estado",
    )
    desde = models.DateTimeField(verbose_name="Desde")
    # Anulable solo para la reserva: un préstamo sin vencimiento es una plaza perdida, y
    # el constraint de abajo lo impide.
    hasta = models.DateTimeField(null=True, blank=True, verbose_name="Hasta")
    motivo = models.CharField(max_length=200, blank=True, verbose_name="Motivo")
    creada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reservas_de_plaza",
        verbose_name="Registró la reserva",
    )
    # Reserva «de derivación» (Emergencia): una de las N camas que el dispositivo guardó para
    # la familia de un caso al aceptar su derivación. Con valor, la reserva **no es de la
    # persona** aunque `ciudadano` lleve al responsable del grupo: queda afuera de los caminos
    # «de la persona» (una reserva por persona, la que el ingreso consume o libera) y solo la
    # consume `reservas_derivacion.consumir_reserva_de_derivacion`. Ver
    # `programas.services.reservas_derivacion`. En `NULL` —todas las anteriores— es una reserva común.
    # No lleva índice compuesto: ver el comentario en `Meta.indexes`.
    derivacion = models.ForeignKey(
        "Derivacion",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reservas",
        verbose_name="Derivación de Emergencia",
    )

    objects = ReservaPlazaQuerySet.as_manager()

    class Meta:
        verbose_name = "Reserva de plaza"
        verbose_name_plural = "Reservas de plaza"
        ordering = ["-desde", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(hasta__isnull=True) | models.Q(hasta__gt=models.F("desde")),
                name="reserva_plaza_hasta_posterior_a_desde",
            ),
            models.CheckConstraint(
                condition=models.Q(tipo="RESERVA") | models.Q(hasta__isnull=False),
                name="reserva_plaza_prestamo_con_vencimiento",
            ),
        ]
        indexes = [
            # El que usa el servicio de ocupación para contar las reservadas por sector.
            models.Index(fields=["plaza", "estado"]),
            models.Index(fields=["ciudadano", "estado"]),
            # **Sin** `(derivacion, estado)`, a propósito. Con `derivacion_id` a la izquierda
            # InnoDB lo adoptaría como índice de la FK (y borraría el implícito), y entonces
            # cada `UPDATE` de `estado` —liberar, consumir— revalidaría la FK con un lock
            # compartido sobre la fila de la **derivación**, después de la plaza y la reserva:
            # al revés del orden global de Emergencia (derivación → plazas → reservas). Liberar
            # desde el mapa una cama de una familia se cruzaría con la mesa que cancela esa
            # derivación (`ERROR 1213`). El índice implícito de la FK, de una sola columna,
            # alcanza: una derivación tiene un puñado de reservas. Lo fija
            # `test_dispositivos_reservas_derivacion.IndiceDeLaDerivacionTests`.
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.plaza}"

    def vigente(self, momento=None):
        momento = momento or timezone.now()
        if self.estado != self.Estado.VIGENTE or self.desde > momento:
            return False
        return self.hasta is None or self.hasta >= momento

    def clean(self):
        super().clean()
        if self.desde and self.hasta and self.hasta <= self.desde:
            raise ValidationError({"hasta": "El vencimiento tiene que ser posterior al inicio."})
        if self.tipo == self.Tipo.PRESTAMO and not self.hasta:
            raise ValidationError({"hasta": "Un préstamo necesita su vencimiento."})
        if self.plaza_id and self.plaza.estado == Plaza.Estado.FUERA_SERVICIO:
            raise ValidationError({"plaza": "No se puede reservar una plaza fuera de servicio."})


class MovimientoEstadiaQuerySet(models.QuerySet):
    """Solo aditivo, como `TrazaDispositivoQuerySet`: un movimiento no se corrige ni se borra."""

    def update(self, **kwargs):
        raise ValidationError("Los movimientos de una estadía son inmutables.")

    def delete(self):
        raise ValidationError("Los movimientos de una estadía no se eliminan.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Los movimientos de una estadía son inmutables.")

    def linea_de_tiempo(self):
        """En el orden en que pasaron. El `id` desempata dos movimientos del mismo instante."""

        return self.order_by("momento", "id")


class MovimientoEstadiaManager(models.Manager.from_queryset(MovimientoEstadiaQuerySet)):
    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Los movimientos de una estadía son inmutables.")


class MovimientoEstadia(TimeStamped):
    """Lo que le pasa a la persona mientras está alojada (MVP v2, etapa 3 · #694).

    Es la **traza por estadía** que el mapeo del mockup pedía para la línea de tiempo de
    P7 (`TrazaDispositivo` es del dispositivo, no de la persona): ingreso, cambio de
    sector o de plaza, cambio de estado y egreso, cada uno con su momento, su
    responsable y su motivo. **Inmutable**, como `TrazaDispositivo`: corregir un
    movimiento sería reescribir la historia de alguien.

    Un solo lugar
    -------------

    Los escriben únicamente los servicios de `programas.services.estadias`
    —`ingresar_persona`, `cambiar_plaza` y `egresar_persona`—, en la misma transacción
    que el cambio que registran, a través de `programas.services.movimientos`. Los de
    ingreso y egreso llevan **exactamente** `Estadia.fecha_ingreso` y
    `Estadia.fecha_egreso` como `momento`: por eso la permanencia, que se calcula de esas
    dos fechas, coincide con la línea de tiempo.

    El turno, a la espera de `Turno` (#695)
    ---------------------------------------

    No hay columna de turno. El turno es una franja horaria **configurable por
    dispositivo** (task 30), así que el de un movimiento se **deriva** de
    `(dispositivo, momento)`: no se guarda un segundo dato que pueda contradecir al
    primero, ni quedan movimientos sin turno por haberse cargado antes de que existiera
    la configuración. Por eso el movimiento lleva su propio `dispositivo` —que es el de
    la estadía y no cambia: un traslado a otra institución es otra estadía— con el
    índice `(dispositivo, momento)`, que es la consulta del censo por turno (task 31).
    Si el día de mañana el turno tuviera que congelarse —que un cambio en los horarios no
    mueva movimientos viejos de turno—, entra como FK anulable a `Turno`, sin tocar nada
    de esto.
    """

    class Tipo(models.TextChoices):
        INGRESO = "INGRESO", "Ingreso"
        CAMBIO_SECTOR = "CAMBIO_SECTOR", "Cambio de sector"
        CAMBIO_PLAZA = "CAMBIO_PLAZA", "Cambio de plaza"
        CAMBIO_ESTADO = "CAMBIO_ESTADO", "Cambio de estado"
        EGRESO = "EGRESO", "Egreso"

    #: Los dos tipos que mueven a la persona de plaza: llevan plaza de destino distinta del origen.
    TIPOS_DE_CAMBIO_DE_PLAZA = (Tipo.CAMBIO_SECTOR, Tipo.CAMBIO_PLAZA)

    estadia = models.ForeignKey(
        Estadia,
        on_delete=models.PROTECT,
        related_name="movimientos",
        verbose_name="Estadía",
    )
    # Es el de la estadía y no cambia nunca. Va repetido para el censo por turno, que
    # pregunta por dispositivo y franja horaria sin pasar por la estadía.
    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.PROTECT,
        related_name="movimientos_de_estadias",
        verbose_name="Dispositivo",
    )
    tipo = models.CharField(max_length=20, choices=Tipo.choices, verbose_name="Tipo de movimiento")
    #: Cuándo pasó, que no es cuándo se cargó (`creado`): un ingreso se puede registrar tarde.
    momento = models.DateTimeField(verbose_name="Momento")
    # Anulable solo por los movimientos que la migración reconstruye de estadías cargadas
    # sin responsable. Los servicios lo exigen siempre: sin usuario no hay permiso que mirar.
    responsable = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="movimientos_de_estadias",
        verbose_name="Responsable",
    )
    motivo = models.TextField(blank=True, verbose_name="Motivo")
    plaza_origen = models.ForeignKey(
        Plaza,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="movimientos_salientes",
        verbose_name="Plaza de origen",
    )
    plaza_destino = models.ForeignKey(
        Plaza,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="movimientos_entrantes",
        verbose_name="Plaza de destino",
    )
    estado_anterior = models.CharField(max_length=10, blank=True, verbose_name="Estado anterior")
    estado_nuevo = models.CharField(max_length=10, blank=True, verbose_name="Estado nuevo")

    objects = MovimientoEstadiaManager()

    class Meta:
        verbose_name = "Movimiento de estadía"
        verbose_name_plural = "Movimientos de estadías"
        ordering = ["momento", "id"]
        base_manager_name = "objects"
        default_manager_name = "objects"
        constraints = [
            # Un cambio de sector o de plaza va a alguna plaza, y a otra.
            models.CheckConstraint(
                condition=~models.Q(tipo__in=["CAMBIO_SECTOR", "CAMBIO_PLAZA"])
                | (models.Q(plaza_destino__isnull=False) & ~models.Q(plaza_origen=models.F("plaza_destino"))),
                name="movimiento_estadia_cambio_a_otra_plaza",
            ),
        ]
        indexes = [
            # La línea de tiempo de la estadía (P7).
            models.Index(fields=["estadia", "momento"]),
            # El censo por turno: movimientos de un dispositivo en una franja horaria.
            models.Index(fields=["dispositivo", "momento"]),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} · estadía {self.estadia_id}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Los movimientos de una estadía son inmutables.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Los movimientos de una estadía no se eliminan.")

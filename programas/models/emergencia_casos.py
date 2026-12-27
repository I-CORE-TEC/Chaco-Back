"""Casos de Emergencia: grupo familiar, derivaciones, contactos, adjuntos y traza."""

import uuid

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from core.models import TimeStamped
from core.rutas_media import ruta_adjunto_emergencia
from core.validators import validar_foto
from legajos.models import Ciudadano
from programas.models.dispositivos import Dispositivo
from programas.models.estadias import Estadia

# ---------------------------------------------------------------------------
# Emergencia · el caso y la mesa (PR 2 del módulo)
# ---------------------------------------------------------------------------


class GrupoFamiliar(TimeStamped):
    """La familia que se evacúa: quién responde y cuántos son, como lo declaró quien relevó.

    Las cantidades son **lo declarado** en el Formulario 1, no personas con nombre: los
    integrantes se vuelven ``IntegranteGrupo`` recién cuando el dispositivo confirma cada
    ficha (etapa 3). ``total_declarado`` lo calcula el servidor (RN-1.2) y es el tamaño del
    grupo para toda la vida del caso: plazas a pedir y fichas a confirmar.

    ``responsable_aparte`` dice cómo se leen las cantidades: con ``True`` son los
    acompañantes y el responsable suma uno más; con ``False`` (los casos anteriores y los
    envíos de una app vieja) el responsable ya está contado adentro.
    """

    class Traslado(models.TextChoices):
        BOMBEROS = "BOMBEROS", "Bomberos"
        EJERCITO = "EJERCITO", "Ejército"
        DEFENSA_CIVIL = "DEFENSA_CIVIL", "Defensa Civil"
        POLICIA = "POLICIA", "Policía"
        MUNICIPIO = "MUNICIPIO", "Municipio"
        AUTOEVACUADO = "AUTOEVACUADO", "Autoevacuado"
        OTRA = "OTRA", "Otra"

    #: Las seis cantidades del paso 2 del Formulario 1, en el orden de la tabla.
    CANTIDADES = ("menores_f", "menores_m", "adultos_f", "adultos_m", "mayores_f", "mayores_m")

    responsable = models.ForeignKey(
        Ciudadano,
        on_delete=models.PROTECT,
        related_name="grupos_emergencia",
        verbose_name="Responsable",
    )
    traslado = models.CharField(max_length=20, choices=Traslado.choices, verbose_name="Fuerza que traslada")
    traslado_otro = models.CharField(max_length=120, blank=True, verbose_name="Otra fuerza que traslada")
    menores_f = models.PositiveSmallIntegerField(default=0, db_default=0, verbose_name="Menores de 16 · femenino")
    menores_m = models.PositiveSmallIntegerField(default=0, db_default=0, verbose_name="Menores de 16 · masculino")
    adultos_f = models.PositiveSmallIntegerField(default=0, db_default=0, verbose_name="Adultos (16 a 59) · femenino")
    adultos_m = models.PositiveSmallIntegerField(default=0, db_default=0, verbose_name="Adultos (16 a 59) · masculino")
    mayores_f = models.PositiveSmallIntegerField(default=0, db_default=0, verbose_name="Mayores (60+) · femenino")
    mayores_m = models.PositiveSmallIntegerField(default=0, db_default=0, verbose_name="Mayores (60+) · masculino")
    dependientes = models.PositiveSmallIntegerField(default=0, db_default=0, verbose_name="Personas con dependencia")
    mayores_dependientes = models.PositiveSmallIntegerField(
        default=0, db_default=0, verbose_name="Mayores dependientes"
    )
    lactantes = models.PositiveSmallIntegerField(default=0, db_default=0, verbose_name="Lactantes")
    total_declarado = models.PositiveSmallIntegerField(verbose_name="Total de personas declarado")
    responsable_aparte = models.BooleanField(
        default=False,
        db_default=False,
        verbose_name="Responsable fuera de las cantidades",
        help_text="Las cantidades son los acompañantes: el total suma al responsable.",
    )

    class Meta:
        verbose_name = "Grupo familiar de Emergencia"
        verbose_name_plural = "Grupos familiares de Emergencia"
        ordering = ["-creado", "-id"]

    def __str__(self):
        personas = "1 persona" if self.total_declarado == 1 else f"{self.total_declarado} personas"
        return f"Familia de {self.responsable.apellido_nombre} · {personas}"

    @property
    def menores(self):
        return self.menores_f + self.menores_m

    @property
    def adultos(self):
        return self.adultos_f + self.adultos_m

    @property
    def mayores(self):
        return self.mayores_f + self.mayores_m

    @classmethod
    def personas_declaradas(cls, cantidades, responsable_aparte):
        """La regla del total (RN-1.2): las seis cantidades, más el responsable si va aparte de ellas."""

        return sum(cantidades[campo] for campo in cls.CANTIDADES) + int(responsable_aparte)

    def suma_de_cantidades(self):
        """Las personas declaradas al relevar: lo que ``total_declarado`` vale al crear el caso."""

        cantidades = {campo: getattr(self, campo) for campo in self.CANTIDADES}
        return self.personas_declaradas(cantidades, self.responsable_aparte)

    @property
    def llegaron_mas(self):
        """¿El dispositivo agregó personas al confirmar (RN-3.8)? «Llegaron 8 sobre 7 declaradas»."""

        return self.total_declarado > self.suma_de_cantidades()


class IntegranteGrupo(TimeStamped):
    """Una persona del grupo, numerada. Se completa cuando el dispositivo confirma su ficha.

    ``ciudadano`` es nulo hasta la confirmación. ``ficha`` es el Formulario 2 con **esquema
    fijo versionado** (decisión 6 del PM): un JSON con la clave ``version`` adentro. El
    validador del mínimo para confirmar llega con la etapa 3; acá solo está el dato.

    «Una persona una sola vez por grupo» es un ``UniqueConstraint`` común sobre
    ``(grupo, ciudadano)``: los ``NULL`` no chocan entre sí en ningún motor del proyecto,
    así que las filas sin confirmar conviven.
    """

    class Parentesco(models.TextChoices):
        JEFE = "JEFE", "Jefe/a de hogar"
        CONYUGE = "CONYUGE", "Cónyuge/pareja"
        HIJO = "HIJO", "Hijo/a"
        OTRO = "OTRO", "Otro"

    grupo = models.ForeignKey(
        GrupoFamiliar,
        on_delete=models.PROTECT,
        related_name="integrantes",
        verbose_name="Grupo familiar",
    )
    orden = models.PositiveSmallIntegerField(verbose_name="N.° dentro del grupo")
    ciudadano = models.ForeignKey(
        Ciudadano,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="integraciones_emergencia",
        verbose_name="Persona",
    )
    parentesco = models.CharField(max_length=10, choices=Parentesco.choices, blank=True, verbose_name="Parentesco")
    parentesco_otro = models.CharField(max_length=80, blank=True, verbose_name="Otro parentesco")
    estadia = models.ForeignKey(
        Estadia,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="integrantes_emergencia",
        verbose_name="Estadía",
    )
    ficha = models.JSONField(default=dict, blank=True, verbose_name="Ficha individual (Formulario 2)")
    ficha_completa = models.BooleanField(default=False, db_default=False, verbose_name="Ficha completa")
    confirmada_en = models.DateTimeField(null=True, blank=True, verbose_name="Confirmada")
    egresado_en = models.DateTimeField(null=True, blank=True, verbose_name="Egreso")

    class Meta:
        verbose_name = "Integrante del grupo familiar"
        verbose_name_plural = "Integrantes del grupo familiar"
        ordering = ["grupo_id", "orden"]
        constraints = [
            models.UniqueConstraint(fields=["grupo", "orden"], name="integrante_orden_unico_por_grupo"),
            # Sin `condition=`: las filas sin persona (NULL) no chocan en MySQL, MariaDB ni SQLite.
            models.UniqueConstraint(fields=["grupo", "ciudadano"], name="integrante_persona_unica_por_grupo"),
        ]
        indexes = [
            # Las personas alojadas de E8 (y A4 de Abastecimiento): `egresado_en IS NULL OR >= x`.
            # Sin él, los egresados de eventos anteriores se recorren enteros (EXPLAIN del Cambio 509).
            models.Index(fields=["egresado_en"], name="integrante_egresado_en_idx"),
        ]

    def __str__(self):
        quien = self.ciudadano.apellido_nombre if self.ciudadano_id else "sin confirmar"
        return f"Integrante {self.orden} · {quien}"

    @property
    def confirmada(self):
        return self.confirmada_en is not None

    @property
    def agregada_en_la_puerta(self):
        """¿La sumó la guardia con «Agregar persona»? Sin columna: las originales son 1 a lo que dijo el Formulario 1.

        ``agregar_integrante`` numera siempre a continuación de la última fila, así que toda fila con ``orden`` mayor
        a ``grupo.suma_de_cantidades()`` es de la puerta y ninguna de las originales lo es. Lee ``self.grupo``.
        """

        return self.orden > self.grupo.suma_de_cantidades()

    @property
    def se_puede_quitar(self):
        """La regla de «Quitar persona»: de la puerta y sin confirmar (sin persona, sin estadía, sin ``confirmada_en``)."""

        return self.agregada_en_la_puerta and not (self.confirmada or self.ciudadano_id or self.estadia_id)


class CasoEmergencia(TimeStamped):
    """Una familia que hay que alojar, desde que se releva hasta que el caso se cierra.

    Lo crea **solo** ``programas.services.emergencia.crear_caso`` y cada cambio de estado
    pasa por ese módulo, que bloquea la fila y deja ``TrazaCaso``.

    Las marcas de tiempo
    --------------------

    ``tomado_en``, ``derivado_en``, ``aceptado_en``, ``alojado_en`` y ``cerrado_en`` **se
    escriben una sola vez**, la primera vez que el caso entra a ese estado (RN-2.9).
    Soltar, reasignar o volver de una derivación cancelada o vencida no las borra: el
    tramo del SLA sigue corriendo desde la primera vez, porque el SLA mide a la familia y
    no al operador. ``marcar`` es la única forma de escribirlas.

    ``relevado_en`` es la única hora que viene del teléfono (cuándo estuvo el agente en el
    lugar, RU-18); ``creado`` es la del servidor al recibir el caso y es desde donde corre
    el tramo «tomar».
    """

    class Origen(models.TextChoices):
        TERRITORIO = "TERRITORIO", "Territorio"
        MESA = "MESA", "Mesa"
        DISPOSITIVO = "DISPOSITIVO", "Ingreso directo"

    class Estado(models.TextChoices):
        NUEVO = "NUEVO", "Nuevo"
        EN_GESTION = "EN_GESTION", "En gestión"
        DERIVADO = "DERIVADO", "Derivado"
        INGRESO_EN_CURSO = "INGRESO_EN_CURSO", "Ingreso en curso"
        ALOJADO = "ALOJADO", "Alojado"
        CERRADO = "CERRADO", "Cerrado"

    class Prioridad(models.TextChoices):
        ALTA = "ALTA", "Alta"
        MEDIA = "MEDIA", "Media"
        BAJA = "BAJA", "Baja"

    class MotivoCierre(models.TextChoices):
        NO_REQUIERE = "NO_REQUIERE", "No requiere alojamiento"
        SIN_CONTACTO = "SIN_CONTACTO", "Sin contacto con la familia"
        ASISTIDO_DOMICILIO = "ASISTIDO_DOMICILIO", "Asistido en domicilio"
        POR_SU_CUENTA = "POR_SU_CUENTA", "Se alojó por su cuenta"
        OTRO = "OTRO", "Otro"
        # No lo elige nadie: lo pone el egreso del último integrante (etapa 3).
        TODOS_EGRESADOS = "TODOS_EGRESADOS", "Todos egresados"

    #: Las marcas del SLA, en el orden en que el caso las va ganando.
    MARCAS = ("tomado_en", "derivado_en", "aceptado_en", "alojado_en", "cerrado_en")
    #: Desde cuántos metros de precisión del GPS la mesa lee «ubicación aproximada» (RN-1.7).
    PRECISION_APROXIMADA_M = 100
    #: Dónde queda, dentro de ``situacion``, lo que escribe la etapa 3 (sin migración). Son
    #: **las** claves: las escriben ``services.emergencia_cierre`` y
    #: ``services.emergencia_sin_derivacion`` y las leen la mesa y la guardia.
    SITUACION_ALOJAMIENTO = "alojamiento"  # sección 4 del Formulario 1 (M2-5)
    SITUACION_DIFERENCIA = "diferencia"  # motivo del cierre con diferencia (RN-3.9)
    SITUACION_EN_LA_PUERTA = "en_la_puerta_de"  # «Avisar a la mesa» (M2-6)
    #: La familia llegó a un dispositivo y la guardia canceló la derivación pendiente a otro (Cambio 579): el caso
    #: ya había sido derivado (``derivado_en`` no se borra), pero vuelve a estar «en la puerta» hasta que la mesa
    #: lo derive de nuevo.
    SITUACION_EN_LA_PUERTA_TRAS_DERIVAR = "en_la_puerta_tras_derivar"
    #: Lo que declaró quien cargó cuando el DNI ya era de otra persona registrada (Cambio 486).
    SITUACION_IDENTIDAD_A_REVISAR = "identidad_a_revisar"
    #: Los ``uuid_cliente`` de los envíos que se **sumaron** a este caso en vez de abrir otro (Cambio 579): un
    #: reenvío del mismo envío no vuelve a ejecutar nada. Lista de ``{"uuid": str, "usuario_id": int}``.
    SITUACION_ENVIOS_SUMADOS = "envios_sumados"
    #: Quién, cuándo y con qué observación la mesa revisó esa identidad (Cambio 486).
    SITUACION_IDENTIDAD_REVISADA = "identidad_revisada"

    numero = models.CharField(max_length=16, unique=True, editable=False, verbose_name="N.° de caso")
    grupo = models.OneToOneField(
        GrupoFamiliar,
        on_delete=models.PROTECT,
        related_name="caso",
        verbose_name="Grupo familiar",
    )
    origen = models.CharField(max_length=12, choices=Origen.choices, verbose_name="Origen")
    estado = models.CharField(
        max_length=20,
        choices=Estado.choices,
        default=Estado.NUEVO,
        db_default=Estado.NUEVO,
        verbose_name="Estado",
    )
    prioridad = models.CharField(max_length=6, choices=Prioridad.choices, verbose_name="Prioridad")
    localidad = models.ForeignKey(
        "core.Localidad",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="casos_emergencia",
        verbose_name="Localidad",
    )
    latitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, verbose_name="Latitud")
    longitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, verbose_name="Longitud")
    precision_m = models.PositiveIntegerField(null=True, blank=True, verbose_name="Precisión del GPS (m)")
    direccion = models.CharField(max_length=240, verbose_name="Dirección")
    # El punto del domicilio de la familia (Cambio 520): lo ubica el backoffice con Google a partir de
    # `direccion` y `localidad`. No es `latitud`/`longitud`, que son el GPS del teléfono al relevar. Es el
    # origen de la distancia del panel «Derivar».
    domicilio_latitud = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True, verbose_name="Latitud del domicilio"
    )
    domicilio_longitud = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True, verbose_name="Longitud del domicilio"
    )
    necesidades = models.JSONField(default=dict, blank=True, verbose_name="Necesidades")
    situacion = models.JSONField(default=dict, blank=True, verbose_name="Situación")
    tomado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="casos_emergencia_tomados",
        verbose_name="Tomado por",
    )
    relevado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="casos_emergencia_relevados",
        verbose_name="Relevado por",
    )
    relevado_en = models.DateTimeField(verbose_name="Relevado")
    tomado_en = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="Tomado")
    derivado_en = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="Derivado")
    aceptado_en = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="Aceptado")
    alojado_en = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="Alojado")
    cerrado_en = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="Cerrado")
    motivo_cierre = models.CharField(
        max_length=20, choices=MotivoCierre.choices, blank=True, verbose_name="Motivo del cierre"
    )
    observacion_cierre = models.TextField(blank=True, verbose_name="Observación del cierre")
    total_alojado = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name="Personas alojadas")
    # App sin conexión: el identificador que generó el teléfono para este envío. Reenviarlo
    # devuelve el mismo caso (RU-16). Único sobre columna anulable y `char(36)` en
    # MySQL/MariaDB (programas.0119); se busca con `core.db.q_uuid_en_texto`.
    uuid_cliente = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="Identificador del envío (app)",
    )

    class Meta:
        verbose_name = "Caso de Emergencia"
        verbose_name_plural = "Casos de Emergencia"
        ordering = ["-creado", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(estado="CERRADO") | models.Q(cerrado_en__isnull=False),
                name="caso_emergencia_cerrado_con_marca",
            ),
        ]
        indexes = [
            # Las solapas de la bandeja y su orden.
            models.Index(fields=["estado", "prioridad"]),
            # «Míos».
            models.Index(fields=["tomado_por", "estado"]),
            # La ventana de RN-5.1 (E1) y la de E8: `~CERRADO OR alojado_en >= x OR cerrado_en >= x`
            # usa *index merge* con estos dos y el de `estado` (EXPLAIN del Cambio 504).
            models.Index(fields=["alojado_en"], name="caso_emerg_alojado_en_idx"),
            models.Index(fields=["cerrado_en"], name="caso_emerg_cerrado_en_idx"),
        ]

    def __str__(self):
        return f"Caso {self.numero}"

    @staticmethod
    def formatear_numero(anio, correlativo):
        """«2026-C-000184»: el año, la serie de casos y el correlativo con seis dígitos."""

        return f"{anio}-C-{correlativo:06d}"

    @property
    def abierto(self):
        return self.estado != self.Estado.CERRADO

    @property
    def con_gps(self):
        return self.latitud is not None and self.longitud is not None

    @property
    def ubicacion_aproximada(self):
        """Con GPS, pero con más de 100 m de error (RN-1.7)."""

        return self.con_gps and self.precision_m is not None and self.precision_m > self.PRECISION_APROXIMADA_M

    @property
    def ingreso_parcial(self):
        """Se alojaron menos personas que las declaradas (cierre con diferencia, etapa 3)."""

        return self.total_alojado is not None and self.total_alojado < self.grupo.total_declarado

    @property
    def en_la_puerta(self):
        """El aviso «En la puerta de X» (M2-6) —``{"dispositivo_id", "dispositivo"}``— o ``None``."""

        return (self.situacion or {}).get(self.SITUACION_EN_LA_PUERTA) or None

    @property
    def esperando_en_la_puerta(self):
        """El dispositivo donde la familia **sigue** esperando (M2-6), o ``""``. Sin consultas.

        «Avisar a la mesa» deja ``en_la_puerta`` en ``situacion`` para siempre; la familia sigue
        en la puerta mientras el caso está abierto y la mesa **nunca** lo derivó: tomarlo no la
        saca, derivarlo sí, y una derivación cancelada no la devuelve **salvo** la que la guardia canceló porque
        la familia llegó a su dispositivo (``en_la_puerta_tras_derivar``, Cambio 579). Es la regla única de la
        marca de E2, el aviso de E3 y el del tablero E1; en SQL, :meth:`q_esperando_en_la_puerta`.
        """

        en_la_puerta = self.en_la_puerta
        if not en_la_puerta or not self.abierto:
            return ""
        if self.derivado_en is not None and not self._en_la_puerta_tras_derivar:
            return ""
        return en_la_puerta.get("dispositivo") or "un dispositivo"

    @property
    def _en_la_puerta_tras_derivar(self):
        """La marca de Cambio 579: vale solo mientras el caso está en la mesa (``NUEVO`` o ``EN_GESTION``)."""

        return bool((self.situacion or {}).get(self.SITUACION_EN_LA_PUERTA_TRAS_DERIVAR)) and self.estado in (
            self.Estado.NUEVO,
            self.Estado.EN_GESTION,
        )

    @classmethod
    def q_esperando_en_la_puerta(cls):
        """El filtro de :attr:`esperando_en_la_puerta` en SQL (``has_key`` anda en SQLite, MySQL y MariaDB)."""

        return ~models.Q(estado=cls.Estado.CERRADO) & (
            models.Q(derivado_en__isnull=True, situacion__has_key=cls.SITUACION_EN_LA_PUERTA)
            | models.Q(
                estado__in=(cls.Estado.NUEVO, cls.Estado.EN_GESTION),
                situacion__has_key=cls.SITUACION_EN_LA_PUERTA,
            )
            & models.Q(situacion__has_key=cls.SITUACION_EN_LA_PUERTA_TRAS_DERIVAR)
        )

    @property
    def identidad_a_revisar(self):
        """``{"nombre", "apellido"}`` tal como los declaró quien cargó, o ``None`` (Cambio 486).

        Nace en ``crear_caso`` cuando el DNI ya era de una persona registrada con otro nombre
        y quien cargaba sostuvo que es otra persona. Queda guardado para siempre: revisarla
        no lo borra.
        """

        return (self.situacion or {}).get(self.SITUACION_IDENTIDAD_A_REVISAR) or None

    @property
    def identidad_revisada(self):
        """``{"por_id", "en", "observacion"}`` de la revisión de la mesa, o ``None``."""

        return (self.situacion or {}).get(self.SITUACION_IDENTIDAD_REVISADA) or None

    @property
    def identidad_pendiente(self):
        """Lo declarado mientras la mesa no lo revisó, o ``None``. Sin consultas.

        Es la regla única de la marca: en SQL, :meth:`q_identidad_pendiente`. No depende del
        estado: un caso cerrado con la identidad sin revisar sigue pendiente.
        """

        if self.identidad_revisada is not None:
            return None
        return self.identidad_a_revisar

    @classmethod
    def q_identidad_pendiente(cls):
        """El filtro de :attr:`identidad_pendiente` en SQL (``has_key`` anda en SQLite, MySQL y MariaDB)."""

        return models.Q(situacion__has_key=cls.SITUACION_IDENTIDAD_A_REVISAR) & ~models.Q(
            situacion__has_key=cls.SITUACION_IDENTIDAD_REVISADA
        )

    @property
    def es_ingreso_directo(self):
        """¿Nació de «Ingresar igual»? Origen dispositivo y **no** un aviso a la mesa (RN-3.10)."""

        return self.origen == self.Origen.DISPOSITIVO and self.SITUACION_EN_LA_PUERTA not in (self.situacion or {})

    @classmethod
    def q_ingreso_directo(cls):
        """El filtro de :attr:`es_ingreso_directo` en SQL (``has_key`` anda en SQLite, MySQL y MariaDB)."""

        return models.Q(origen=cls.Origen.DISPOSITIVO) & ~models.Q(situacion__has_key=cls.SITUACION_EN_LA_PUERTA)

    @classmethod
    def q_en_la_ventana(cls, desde):
        """Los casos de una ventana del tablero: abiertos, o alojados o cerrados desde ``desde``.

        Es la ventana de RN-5.1 (E1) y la de la foto de situación (E8). Con los índices de
        ``alojado_en`` y ``cerrado_en`` (``programas.0128``) y el de ``(estado, prioridad)``, el ``OR``
        usa *index merge* en vez de recorrer la tabla (EXPLAIN de los Cambios 504 y 508).
        """

        return ~models.Q(estado=cls.Estado.CERRADO) | models.Q(alojado_en__gte=desde) | models.Q(cerrado_en__gte=desde)

    @property
    def alojamiento(self):
        """La sección 4 del Formulario 1 que dejó «Familia alojada», o ``None``."""

        return (self.situacion or {}).get(self.SITUACION_ALOJAMIENTO)

    @property
    def diferencia(self):
        """El motivo del cierre con diferencia (RN-3.9), o ``None``."""

        return (self.situacion or {}).get(self.SITUACION_DIFERENCIA)

    @property
    def carpeta_media(self):
        """La carpeta de sus fotos bajo ``emergencia/casos/``: opaca y estable.

        Sale del id y no de ``uuid_cliente``, que los casos cargados por la mesa no tienen.
        """

        if self.pk is None:
            raise ValueError("Un caso sin guardar no tiene carpeta de archivos.")
        return uuid.uuid5(uuid.NAMESPACE_OID, f"chaco.emergencia.caso.{self.pk}").hex

    def marcar(self, marca, momento):
        """Escribe una marca del SLA **solo si todavía no tiene valor** (RN-2.9).

        Devuelve si la escribió. No guarda: el servicio decide el ``update_fields``.
        """

        if marca not in self.MARCAS:
            raise ValueError(f"«{marca}» no es una marca de tiempo del caso.")
        if getattr(self, marca) is not None:
            return False
        setattr(self, marca, momento)
        return True


class DerivacionQuerySet(models.QuerySet):
    def en_curso(self):
        """Las que todavía esperan o están recibiendo a la familia: vigentes **y** con el caso derivado o con el ingreso abierto.

        Una derivación aceptada no vuelve a cambiar de estado después de alojar: queda `ACEPTADA` aunque
        el caso ya esté alojado o cerrado. Lo que dice si sigue en curso es el caso.
        """

        return self.filter(
            estado__in=Derivacion.ESTADOS_VIGENTES,
            caso__estado__in=(CasoEmergencia.Estado.DERIVADO, CasoEmergencia.Estado.INGRESO_EN_CURSO),
        )


class Derivacion(TimeStamped):
    """El pedido de la mesa a un dispositivo para que aloje a la familia de un caso.

    La clave de vigencia
    --------------------

    Un caso tiene **a lo sumo una** derivación pendiente o aceptada (RN-2.6).
    ``clave_vigente`` vale el id del caso mientras la derivación está en uno de esos dos
    estados y ``NULL`` apenas deja de estarlo, con un ``UniqueConstraint`` **sin
    ``condition``** encima: es el patrón de ``Estadia.clave_alojamiento`` y existe por el
    mismo motivo —un constraint condicional Django lo ignora en MySQL y en MariaDB, pasa
    los tests en SQLite y no existe en producción—.

    ``save()`` deriva la clave del estado, así que quien cambie el estado no la puede
    dejar desalineada; un ``update()`` masivo que lo intente choca con el ``CHECK``.

    Derivar **no reserva plazas**: las reserva el dispositivo al aceptar, que es quien
    elige las camas (etapa 3).
    """

    class Estado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        ACEPTADA = "ACEPTADA", "Aceptada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        VENCIDA = "VENCIDA", "Vencida"
        CANCELADA = "CANCELADA", "Cancelada"

    #: Los estados en los que la derivación ocupa el lugar de «la vigente» del caso.
    ESTADOS_VIGENTES = (Estado.PENDIENTE, Estado.ACEPTADA)

    objects = DerivacionQuerySet.as_manager()

    caso = models.ForeignKey(
        CasoEmergencia,
        on_delete=models.PROTECT,
        related_name="derivaciones",
        verbose_name="Caso",
    )
    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.PROTECT,
        related_name="derivaciones_emergencia",
        verbose_name="Dispositivo",
    )
    # A qué edificio de la institución va la familia (Cambio 520): una institución puede ocupar varios.
    # Nulo en las derivaciones anteriores y en las que se hacen a una institución con camas en sectores
    # que todavía no tienen edificio asignado.
    edificio = models.ForeignKey(
        "Edificio",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="derivaciones_emergencia",
        verbose_name="Edificio",
    )
    estado = models.CharField(
        max_length=10,
        choices=Estado.choices,
        default=Estado.PENDIENTE,
        db_default=Estado.PENDIENTE,
        verbose_name="Estado",
    )
    plazas_pedidas = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)], verbose_name="Plazas pedidas")
    vence_en = models.DateTimeField(verbose_name="Vence")
    derivada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="derivaciones_emergencia_hechas",
        verbose_name="Derivada por",
    )
    respondida_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="derivaciones_emergencia_respondidas",
        verbose_name="Respondida por",
    )
    respondida_en = models.DateTimeField(null=True, blank=True, verbose_name="Respondida")
    motivo = models.CharField(max_length=200, blank=True, verbose_name="Motivo")
    observacion = models.TextField(blank=True, verbose_name="Observación")
    # `editable=False`: la deriva `save()` del estado. Ver el docstring de la clase.
    clave_vigente = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="Clave de vigencia",
    )

    class Meta:
        verbose_name = "Derivación de Emergencia"
        verbose_name_plural = "Derivaciones de Emergencia"
        ordering = ["-creado", "-id"]
        constraints = [
            # Sin `condition=`, a propósito: es la única garantía de «una vigente por caso»
            # que existe de verdad en MySQL y en MariaDB.
            models.UniqueConstraint(fields=["clave_vigente"], name="derivacion_clave_vigente_unica"),
            # Lo que mantiene honesta a la clave: vigente ⇒ con clave; resuelta ⇒ sin clave.
            models.CheckConstraint(
                condition=models.Q(estado__in=["PENDIENTE", "ACEPTADA"], clave_vigente__isnull=False)
                | models.Q(estado__in=["RECHAZADA", "VENCIDA", "CANCELADA"], clave_vigente__isnull=True),
                name="derivacion_estado_coherente_con_la_clave",
            ),
        ]
        indexes = [
            # Lo que busca la guardia: las derivaciones pendientes de su dispositivo.
            models.Index(fields=["dispositivo", "estado"]),
            # E8 lee por estado sin dispositivo: las pendientes de toda la red y las rechazadas o
            # vencidas creadas desde el inicio de la ventana. El de arriba no sirve para eso
            # (EXPLAIN del Cambio 509: de recorrer la tabla a un `range`).
            models.Index(fields=["estado", "creado"], name="derivacion_estado_creado_idx"),
        ]

    def __str__(self):
        return f"Derivación del caso {self.caso.numero} a {self.dispositivo.nombre}"

    @property
    def vigente(self):
        return self.estado in self.ESTADOS_VIGENTES

    def save(self, *args, **kwargs):
        self.clave_vigente = self.caso_id if self.vigente else None
        campos = kwargs.get("update_fields")
        if campos is not None and "estado" in campos and "clave_vigente" not in campos:
            kwargs["update_fields"] = [*campos, "clave_vigente"]
        return super().save(*args, **kwargs)


class ContactoCaso(TimeStamped):
    """Un contacto de la mesa con la familia. Es un registro manual: no envía nada (RU-21)."""

    class Canal(models.TextChoices):
        LLAMADA = "LLAMADA", "Llamada"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        SMS = "SMS", "SMS"
        PRESENCIAL = "PRESENCIAL", "Presencial"

    class Resultado(models.TextChoices):
        ATENDIO = "ATENDIO", "Atendió"
        NO_ATENDIO = "NO_ATENDIO", "No atendió"
        NUMERO_ERRONEO = "NUMERO_ERRONEO", "Número erróneo"
        OTRO = "OTRO", "Otro"

    caso = models.ForeignKey(
        CasoEmergencia,
        on_delete=models.PROTECT,
        related_name="contactos",
        verbose_name="Caso",
    )
    canal = models.CharField(max_length=12, choices=Canal.choices, verbose_name="Canal")
    resultado = models.CharField(max_length=16, choices=Resultado.choices, verbose_name="Resultado")
    observacion = models.TextField(blank=True, verbose_name="Observación")
    por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="contactos_emergencia",
        verbose_name="Registrado por",
    )
    momento = models.DateTimeField(verbose_name="Momento del contacto")

    class Meta:
        verbose_name = "Contacto con la familia"
        verbose_name_plural = "Contactos con la familia"
        ordering = ["-momento", "-id"]

    def __str__(self):
        return f"{self.get_canal_display()} · {self.get_resultado_display()} · caso {self.caso.numero}"


class AdjuntoCaso(TimeStamped):
    """Una foto del caso: la vivienda o el acceso. A lo sumo una de cada una (RN-1.9).

    Es un dato personal de la familia: vive detrás de login bajo
    ``emergencia/casos/<carpeta opaca del caso>/`` con nombre opaco (``core.rutas_media``) y
    la sirve ``core.views.media`` a quien trabaja en la mesa (RU-17).
    """

    class Tipo(models.TextChoices):
        VIVIENDA = "VIVIENDA", "Foto de la vivienda"
        ACCESO = "ACCESO", "Foto del acceso"

    caso = models.ForeignKey(
        CasoEmergencia,
        on_delete=models.PROTECT,
        related_name="adjuntos",
        verbose_name="Caso",
    )
    archivo = models.FileField(upload_to=ruta_adjunto_emergencia, validators=[validar_foto], verbose_name="Foto")
    tipo = models.CharField(max_length=10, choices=Tipo.choices, verbose_name="Tipo")
    cargado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Cargado por",
    )

    class Meta:
        verbose_name = "Foto de un caso de Emergencia"
        verbose_name_plural = "Fotos de casos de Emergencia"
        ordering = ["caso_id", "tipo"]
        constraints = [
            models.UniqueConstraint(fields=["caso", "tipo"], name="adjunto_caso_uno_por_tipo"),
        ]

    def __str__(self):
        return f"{self.get_tipo_display()} · caso {self.caso.numero}"

    @property
    def carpeta_media(self):
        return self.caso.carpeta_media


class TrazaCasoQuerySet(models.QuerySet):
    """Evita vías masivas de mutación para una auditoría solo-aditiva."""

    def update(self, **kwargs):
        raise ValidationError("Las trazas de un caso son inmutables.")

    def delete(self):
        raise ValidationError("Las trazas de un caso no se eliminan.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las trazas de un caso son inmutables.")


class TrazaCasoManager(models.Manager.from_queryset(TrazaCasoQuerySet)):
    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las trazas de un caso son inmutables.")


class TrazaCaso(models.Model):
    """Historial inmutable de un caso de Emergencia: una fila por cada cosa que le pasó (RU-15).

    Es además el reloj de la inactividad: «sin avance» es «sin traza nueva» (RN-2.8). No
    hereda ``TimeStamped`` porque una fila que no se modifica no tiene ``modificado``
    (igual que ``TrazaDispositivo``).

    ``accion`` no lleva ``choices``, como en ``TrazaDispositivo``: las etapas siguientes
    del módulo suman acciones y eso no tiene que costar una migración cada vez. Los
    valores de esta etapa están en ``Accion``.
    """

    class Accion(models.TextChoices):
        CREADO = "CREADO", "Caso creado"
        TOMADO = "TOMADO", "Tomado"
        SOLTADO = "SOLTADO", "Soltado"
        REASIGNADO = "REASIGNADO", "Reasignado"
        PRIORIDAD = "PRIORIDAD", "Cambio de prioridad"
        CONTACTO = "CONTACTO", "Contacto con la familia"
        DERIVADO = "DERIVADO", "Derivado"
        DERIVACION_CANCELADA = "DERIVACION_CANCELADA", "Derivación cancelada"
        CERRADO = "CERRADO", "Cerrado sin alojamiento"
        # Las dos del cron (`procesar_vencimientos`): la traza va sin usuario.
        DERIVACION_VENCIDA = "DERIVACION_VENCIDA", "Derivación vencida"
        DEVUELTO_POR_INACTIVIDAD = "DEVUELTO_POR_INACTIVIDAD", "Devuelto a la bandeja por inactividad"
        # Etapa 3 · alojar (`programas.services.emergencia_alojar`): lo que hace la guardia del dispositivo.
        DERIVACION_ACEPTADA = "DERIVACION_ACEPTADA", "Derivación aceptada"
        DERIVACION_RECHAZADA = "DERIVACION_RECHAZADA", "Derivación rechazada"
        INTEGRANTE_CONFIRMADO = "INTEGRANTE_CONFIRMADO", "Persona confirmada con cama"
        FICHA_ACTUALIZADA = "FICHA_ACTUALIZADA", "Ficha individual actualizada"
        INTEGRANTE_AGREGADO = "INTEGRANTE_AGREGADO", "Persona agregada por el dispositivo"
        INTEGRANTE_QUITADO = "INTEGRANTE_QUITADO", "Persona agregada por error, quitada por el dispositivo"
        ALOJADO = "ALOJADO", "Familia alojada"
        ALOJADO_CON_DIFERENCIA = "ALOJADO_CON_DIFERENCIA", "Ingreso cerrado con diferencia"
        INGRESO_CANCELADO = "INGRESO_CANCELADO", "Ingreso cancelado"
        INGRESO_DIRECTO = "INGRESO_DIRECTO", "Ingreso directo en el dispositivo"
        AVISO_A_LA_MESA = "AVISO_A_LA_MESA", "Aviso a la mesa desde el dispositivo"
        INTEGRANTE_EGRESADO = "INTEGRANTE_EGRESADO", "Egreso de un integrante"
        CERRADO_POR_EGRESO = "CERRADO_POR_EGRESO", "Cerrado: todos egresados"
        # Cambio 579 · una familia, un caso abierto: lo que se suma al caso en vez de abrir otro.
        RELEVAMIENTO_REPETIDO = "RELEVAMIENTO_REPETIDO", "Familia relevada de nuevo en territorio"
        PERSONAS_SUMADAS = "PERSONAS_SUMADAS", "Personas sumadas a la familia alojada"
        CASO_NUEVO_DE_LA_FAMILIA = "CASO_NUEVO_DE_LA_FAMILIA", "La mesa abrió otro caso para la misma familia"
        # Cambio 588 · la supervisión corrige la mesa (sin `choices` en la columna: no hay migración).
        CERRADO_POR_LA_MESA = "CERRADO_POR_LA_MESA", "Cerrado por la mesa: la familia ya no está"
        REABIERTO = "REABIERTO", "Caso reabierto"

    caso = models.ForeignKey(
        CasoEmergencia,
        on_delete=models.PROTECT,
        related_name="trazas",
        verbose_name="Caso",
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="trazas_casos_emergencia",
        verbose_name="Usuario",
    )
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    accion = models.CharField(max_length=40, verbose_name="Acción")
    estado_anterior = models.CharField(max_length=20, blank=True, verbose_name="Estado anterior")
    estado_nuevo = models.CharField(max_length=20, blank=True, verbose_name="Estado nuevo")
    detalle = models.TextField(blank=True, verbose_name="Detalle")
    # RU-13: quien supervisa actúa sobre un caso ajeno sin tomarlo, y queda dicho.
    por_supervisor = models.BooleanField(default=False, db_default=False, verbose_name="Por supervisor")
    objects = TrazaCasoManager()

    class Meta:
        verbose_name = "Traza de caso de Emergencia"
        verbose_name_plural = "Trazas de casos de Emergencia"
        ordering = ["creado_en", "id"]
        base_manager_name = "objects"
        default_manager_name = "objects"

    def __str__(self):
        return f"Caso {self.caso.numero} · {self.accion_legible}"

    @property
    def accion_legible(self):
        try:
            return self.Accion(self.accion).label
        except ValueError:
            return self.accion

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Las trazas de un caso son inmutables.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Las trazas de un caso no se eliminan.")

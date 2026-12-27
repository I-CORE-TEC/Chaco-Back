"""Turnos, bitácora e inspecciones edilicias de una institución."""

from datetime import datetime, timedelta

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.models import TimeStamped
from core.rutas_media import ruta_adjunto_bitacora, ruta_foto_inspeccion
from core.validators import validar_adjunto, validar_foto
from programas.models.dispositivos import Dispositivo, Edificio
from programas.models.estadias import Estadia, MovimientoEstadia


class Turno(TimeStamped):
    """Un turno de trabajo del dispositivo, con su horario (MVP v2, etapa 3 · #695).

    Lo configura cada institución: el CIS N.º 3 trabaja Mañana 06-14, Tarde 14-22 y Noche
    22-06, y otra puede tener dos turnos de doce horas o una sola guardia.

    **El turno nocturno cruza la medianoche** y se declara tal cual: `hora_hasta` menor
    que `hora_desde`. Un turno con las dos horas iguales es una guardia de 24 h. Qué
    turno rige en un momento dado y a qué **fecha operativa** pertenece —la Noche que
    empieza el lunes es del lunes aunque sea martes 03:00— lo resuelve un solo lugar:
    `programas.services.bitacora.turno_vigente`.

    Que dos turnos activos del mismo dispositivo no se superpongan **no** lo dice el
    esquema —es una regla sobre intervalos circulares que ningún constraint expresa— y la
    sostiene el servicio que los da de alta, bloqueando la fila del dispositivo.
    """

    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.PROTECT,
        related_name="turnos",
        verbose_name="Dispositivo",
    )
    nombre = models.CharField(max_length=60, verbose_name="Nombre")
    hora_desde = models.TimeField(verbose_name="Desde")
    hora_hasta = models.TimeField(verbose_name="Hasta")
    orden = models.PositiveSmallIntegerField(default=0, verbose_name="Orden")
    activo = models.BooleanField(default=True, verbose_name="Activo")

    class Meta:
        verbose_name = "Turno"
        verbose_name_plural = "Turnos"
        # Por `dispositivo_id`: ver el comentario del ordering de Sector.
        ordering = ["dispositivo_id", "orden", "hora_desde"]
        constraints = [
            models.UniqueConstraint(fields=["dispositivo", "nombre"], name="turno_nombre_unico_por_dispositivo"),
        ]

    def __str__(self):
        return f"{self.nombre} · {self.hora_desde:%H:%M}–{self.hora_hasta:%H:%M}"

    @property
    def cruza_medianoche(self):
        """El nocturno (22-06) y la guardia de 24 h terminan al día siguiente de empezar."""

        return self.hora_hasta <= self.hora_desde

    def ventana(self, fecha_operativa):
        """El intervalo `[inicio, fin)` del turno de esa fecha operativa, en hora local con zona."""

        zona = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime.combine(fecha_operativa, self.hora_desde), zona)
        dia_fin = fecha_operativa + timedelta(days=1) if self.cruza_medianoche else fecha_operativa
        fin = timezone.make_aware(datetime.combine(dia_fin, self.hora_hasta), zona)
        return inicio, fin


class AdjuntoBitacora(TimeStamped):
    """Un archivo de la bitácora del turno: el acta del incidente, la foto del daño.

    Cuelga del **dispositivo** y no de una entrada: las versiones de una entrada lo
    comparten (`EntradaBitacora.adjuntos` es varios a varios), así que corregir el texto
    no obliga a volver a subir el acta, y la versión anterior conserva los archivos que
    tenía. El dispositivo es además lo que `core.views.media` mira para decidir quién
    lo baja.
    """

    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.PROTECT,
        related_name="adjuntos_bitacora",
        verbose_name="Dispositivo",
    )
    archivo = models.FileField(upload_to=ruta_adjunto_bitacora, validators=[validar_adjunto], verbose_name="Archivo")
    nombre_original = models.CharField(max_length=255, blank=True, verbose_name="Nombre original")
    subido_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="adjuntos_bitacora",
        verbose_name="Subido por",
    )

    class Meta:
        verbose_name = "Adjunto de bitácora"
        verbose_name_plural = "Adjuntos de bitácora"
        ordering = ["creado", "id"]

    def __str__(self):
        return self.nombre_original or self.archivo.name


class EntradaBitacoraQuerySet(models.QuerySet):
    """Las entradas **no se pisan**: ni `update`, ni `delete`, ni `bulk_update` en masa.

    Corregir es agregar una versión (`programas.services.bitacora.corregir_entrada`).
    """

    def update(self, **kwargs):
        raise ValidationError("Las entradas de bitácora no se modifican: se corrigen con una versión nueva.")

    def delete(self):
        raise ValidationError("Las entradas de bitácora no se eliminan.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las entradas de bitácora no se modifican: se corrigen con una versión nueva.")

    def vigentes(self):
        """La última versión de cada entrada: las que nadie corrigió todavía."""

        return self.filter(correccion__isnull=True)


class EntradaBitacoraManager(models.Manager.from_queryset(EntradaBitacoraQuerySet)):
    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las entradas de bitácora no se modifican: se corrigen con una versión nueva.")


class EntradaBitacora(TimeStamped):
    """Una novedad del turno (MVP v2, etapa 3 · #695). Reemplaza al parte diario.

    El parte diario era una fila por turno que el turno siguiente **sobrescribía**. Acá
    cada novedad es una fila y **nada se pisa**:

    * **Corregir es agregar.** La corrección es una fila nueva con `version` + 1 que
      apunta a la que corrige (`version_anterior`) y a la primera de la cadena
      (`entrada_original`). La anterior queda como estaba y se sigue viendo; el texto
      nunca se actualiza. El manager no ofrece `update` ni `delete`, y `save()` sobre
      una fila ya guardada falla.
    * **Dos operadores no se pisan.** `version_anterior` es uno a uno: una versión se
      corrige **una sola vez**, y la segunda corrección simultánea de la misma versión la
      rechaza la base —un `UNIQUE` común sobre una columna anulable, que existe en los
      tres motores—. El servicio además bloquea la entrada original con
      `select_for_update()`, así que el segundo espera, ve la corrección del primero y
      recibe un error que lo dice, en vez de un `IntegrityError`. `UNIQUE
      (entrada_original, version)` es la misma garantía dicha por el número de versión.
      Ninguno de los dos es un `UniqueConstraint(condition=...)`, que en MySQL y en
      MariaDB **no existe** (ver el docstring de `Estadia`).

    La **fecha operativa** se guarda y no se deriva al leer: es la del turno, no la del
    reloj —la Noche que empieza el lunes es del lunes aunque la novedad sea del martes
    03:00— y la calcula `turno_vigente` en hora local. Guardarla permite filtrar el día
    por un `DateField`, sin ningún `Trunc*` sobre `momento`, que en ECOM se vuelve
    `CONVERT_TZ` y da `NULL`.
    """

    class Tipo(models.TextChoices):
        # Las que carga el operador: «Tipos de novedad de bitácora» del mockup P14.
        GENERAL = "GENERAL", "General"
        INCIDENTE = "INCIDENTE", "Incidente"
        VISITA = "VISITA", "Visita"
        SALUD = "SALUD", "Salud"
        ALIMENTOS = "ALIMENTOS", "Alimentos"
        LIMPIEZA = "LIMPIEZA", "Limpieza"
        MANTENIMIENTO = "MANTENIMIENTO", "Mantenimiento"
        # Las que genera el sistema desde la estadía y el pase (P10: «automática»).
        INGRESO = "INGRESO", "Ingreso"
        EGRESO = "EGRESO", "Egreso"
        MOVIMIENTO = "MOVIMIENTO", "Movimiento"
        PERMISO = "PERMISO", "Permiso"
        PASE = "PASE", "Pase de guardia"

    class Origen(models.TextChoices):
        MANUAL = "MANUAL", "Manual"
        AUTOMATICA = "AUTOMATICA", "Automática"

    #: Los tipos que solo puede escribir el sistema: un operador que cargara un
    #: «Ingreso» a mano tendría una novedad que no corresponde a ninguna estadía.
    TIPOS_AUTOMATICOS = frozenset({"INGRESO", "EGRESO", "MOVIMIENTO", "PERMISO", "PASE"})

    #: Tono del badge del tipo, para la pieza `_entradas_bitacora.html`. Vive acá, con el
    #: enum del que es tabla de traducción, y no en el servicio que arma la pantalla de la
    #: bitácora: la solapa Novedades del detalle de la estadía dibuja las mismas entradas y
    #: necesita el mismo tono, y un selector no tiene por qué importar de un service para
    #: conseguirlo. Un tipo sin fila cae en el gris de la pieza.
    TONO_POR_TIPO = {
        Tipo.INCIDENTE: "danger",
        Tipo.SALUD: "warning",
        Tipo.VISITA: "info",
        Tipo.INGRESO: "success",
        Tipo.MOVIMIENTO: "info",
        Tipo.PERMISO: "warning",
        Tipo.PASE: "brand",
    }

    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.PROTECT,
        related_name="entradas_bitacora",
        verbose_name="Dispositivo",
    )
    turno = models.ForeignKey(
        Turno,
        on_delete=models.PROTECT,
        related_name="entradas",
        verbose_name="Turno",
    )
    # El edificio de la novedad (Cambio 523): con alcance Edificios solo se ven las de sus edificios. NULL (las
    # anteriores, o las de un sector sin edificio) solo las ve quien tiene toda la institución.
    edificio = models.ForeignKey(
        "Edificio",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="entradas_bitacora",
        verbose_name="Edificio",
    )
    fecha_operativa = models.DateField(verbose_name="Fecha operativa")
    momento = models.DateTimeField(verbose_name="Fecha y hora")
    responsable = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="entradas_bitacora",
        verbose_name="Responsable",
    )
    tipo = models.CharField(max_length=20, choices=Tipo.choices, verbose_name="Tipo")
    origen = models.CharField(
        max_length=12,
        choices=Origen.choices,
        default=Origen.MANUAL,
        verbose_name="Origen",
    )
    # El movimiento que generó la novedad automática, y **uno a uno**: un ingreso, un
    # egreso o un cambio de plaza dejan UNA entrada y no dos. No es una comodidad de
    # lectura: es la garantía de que un reintento —el doble clic, el POST repetido, el
    # servicio llamado dos veces— no duplique la novedad en la bitácora del turno. Es un
    # UNIQUE común sobre una columna anulable (las manuales van en NULL y los NULL no
    # chocan), que existe en MySQL y en MariaDB; un `UniqueConstraint(condition=...)` no.
    movimiento = models.OneToOneField(
        MovimientoEstadia,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="entrada_bitacora",
        verbose_name="Movimiento que la generó",
    )
    texto = models.TextField(verbose_name="Texto")
    # Las estadías y no las personas sueltas: la persona involucrada en una novedad del
    # turno es alguien alojado en **este** dispositivo, y la estadía lo dice —y lo
    # acota— sin otra consulta. Lleva a la persona (`estadia.ciudadano`) y deja la
    # novedad colgando de la estadía para su línea de tiempo.
    personas = models.ManyToManyField(
        Estadia,
        blank=True,
        related_name="entradas_bitacora",
        verbose_name="Personas involucradas",
    )
    adjuntos = models.ManyToManyField(
        AdjuntoBitacora,
        blank=True,
        related_name="entradas",
        verbose_name="Adjuntos",
    )
    version = models.PositiveSmallIntegerField(default=1, verbose_name="Versión")
    entrada_original = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="correcciones",
        verbose_name="Entrada original",
    )
    version_anterior = models.OneToOneField(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="correccion",
        verbose_name="Versión que corrige",
    )
    motivo_correccion = models.CharField(max_length=255, blank=True, verbose_name="Motivo de la corrección")

    objects = EntradaBitacoraManager()

    class Meta:
        verbose_name = "Entrada de bitácora"
        verbose_name_plural = "Entradas de bitácora"
        ordering = ["momento", "id"]
        base_manager_name = "objects"
        default_manager_name = "objects"
        constraints = [
            # Sin `condition=`: la versión 1 lleva `entrada_original` en NULL y los NULL no
            # chocan entre sí; desde la 2, el par es único en los tres motores.
            models.UniqueConstraint(fields=["entrada_original", "version"], name="entrada_bitacora_version_unica"),
            models.CheckConstraint(
                condition=models.Q(version=1, entrada_original__isnull=True, version_anterior__isnull=True)
                | models.Q(version__gt=1, entrada_original__isnull=False, version_anterior__isnull=False),
                name="entrada_bitacora_cadena_de_versiones",
            ),
            models.CheckConstraint(condition=~models.Q(texto=""), name="entrada_bitacora_con_texto"),
        ]
        indexes = [
            # El de la pantalla del turno y del censo: un dispositivo, un día, un turno.
            models.Index(fields=["dispositivo", "fecha_operativa", "turno"]),
        ]

    def __str__(self):
        return (
            f"{self.dispositivo.codigo} · {self.fecha_operativa:%d/%m/%Y} · {self.get_tipo_display()} v{self.version}"
        )

    @property
    def raiz_id(self):
        """La primera versión de la cadena: la propia fila si es la versión 1."""

        return self.entrada_original_id or self.pk

    def versiones(self):
        """Todas las versiones de la cadena, de la primera a la última. Ninguna se pierde."""

        raiz = self.raiz_id
        return EntradaBitacora.objects.filter(models.Q(pk=raiz) | models.Q(entrada_original_id=raiz)).order_by(
            "version"
        )

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Las entradas de bitácora no se modifican: se corrigen con una versión nueva.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Las entradas de bitácora no se eliminan.")

    def clean(self):
        super().clean()
        if not (self.texto or "").strip():
            raise ValidationError({"texto": "La novedad necesita un texto."})
        if self.origen == self.Origen.MANUAL and self.tipo in self.TIPOS_AUTOMATICOS:
            raise ValidationError({"tipo": "Ese tipo de novedad lo genera el sistema, no se carga a mano."})
        if self.origen == self.Origen.MANUAL and self.movimiento_id:
            raise ValidationError({"movimiento": "Solo una novedad automática cuelga de un movimiento de estadía."})
        if self.turno_id and self.dispositivo_id and self.turno.dispositivo_id != self.dispositivo_id:
            raise ValidationError({"turno": "El turno tiene que ser del dispositivo de la entrada."})


def _relaciones_de_la_entrada_inmutables(sender, instance, action, reverse, **kwargs):
    """Una versión ya guardada no cambia sus personas ni sus adjuntos.

    Es la misma regla que el texto —corregir es agregar una versión— aplicada a las dos
    relaciones varios a varios, que `save()` no ve. Solo las escribe
    `programas.services.bitacora` mientras crea la versión, con la marca
    `_relaciones_abiertas` puesta sobre esa instancia. Desde el otro lado
    (`estadia.entradas_bitacora.add(...)`) no hay marca posible: siempre falla.
    """

    if action not in ("pre_add", "pre_remove", "pre_clear"):
        return
    if not reverse and getattr(instance, "_relaciones_abiertas", False):
        return
    raise ValidationError(
        "Las personas y los adjuntos de una entrada de bitácora no se cambian: se corrige con una versión nueva."
    )


for _through in (EntradaBitacora.personas.through, EntradaBitacora.adjuntos.through):
    models.signals.m2m_changed.connect(
        _relaciones_de_la_entrada_inmutables,
        sender=_through,
        dispatch_uid=f"entrada_bitacora_inmutable_{_through._meta.model_name}",
    )


class InspeccionEdificio(TimeStamped):
    """Un relevamiento edilicio: la tarea que el coordinador asigna y el agente carga (MVP v2, etapa 4 · #700).

    En pantalla se llama **«Relevamiento»**, que es el vocabulario del cliente; en el
    código no, porque `Relevamiento` ya es el modelo de Becas con sus capacidades.

    **Cuelga del edificio, no del sector ni del dispositivo** (decisión del PM del
    08/10/2026): un predio compartido —el parador, el geriátrico y Sotai en el mismo
    inmueble de Resistencia— se releva una vez y el resultado lo ven todas las
    instituciones que lo ocupan, por `Edificio.dispositivos`.

    El circuito lo maneja `programas.services.inspecciones`: el coordinador crea y
    asigna (elige el edificio y el agente; el agente no elige qué relevar), puede
    reasignar o cancelar mientras está en curso, y el agente asignado registra el
    resultado —criticidad, observaciones y fotos—.

    **Escala de criticidad y estados son defaults a confirmar con el Ministerio.** Están
    como `TextChoices` para que cambiarlos sea tocar la lista, no el modelo: los
    constraints de abajo no enumeran valores, solo exigen que el relevamiento realizado
    tenga **alguna** criticidad. «Vencido», «por vencer» y «al día» del mockup (P21) no
    son estados: se derivan de `fecha_vencimiento` y de la última realizada.
    """

    class Estado(models.TextChoices):
        ASIGNADA = "ASIGNADA", "Asignado · en campo"
        REALIZADA = "REALIZADA", "Completado"
        CANCELADA = "CANCELADA", "Cancelado"

    class Criticidad(models.TextChoices):
        # Tres niveles, uno por color del semáforo (task 40). El mockup muestra el estado
        # físico como Bueno / Regular; la escala real la define el Ministerio.
        BAJA = "BAJA", "Baja · en buen estado"
        MEDIA = "MEDIA", "Media · estado regular"
        ALTA = "ALTA", "Alta · requiere intervención"

    edificio = models.ForeignKey(
        Edificio,
        on_delete=models.PROTECT,
        related_name="inspecciones",
        verbose_name="Edificio",
    )
    estado = models.CharField(
        max_length=12,
        choices=Estado.choices,
        default=Estado.ASIGNADA,
        verbose_name="Estado",
    )
    criticidad = models.CharField(
        max_length=12,
        choices=Criticidad.choices,
        blank=True,
        verbose_name="Criticidad",
    )
    observaciones = models.TextField(blank=True, verbose_name="Observaciones")
    indicaciones = models.TextField(blank=True, verbose_name="Indicaciones para el agente")
    asignado_a = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="inspecciones_asignadas",
        verbose_name="Agente asignado",
    )
    creado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="inspecciones_creadas",
        verbose_name="Creado por",
    )
    fecha_vencimiento = models.DateField(verbose_name="Vence")
    realizada_en = models.DateTimeField(null=True, blank=True, verbose_name="Fecha de realización")
    realizada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Realizado por",
    )
    motivo_cancelacion = models.CharField(max_length=200, blank=True, verbose_name="Motivo de la cancelación")
    revisado_en = models.DateTimeField(null=True, blank=True, verbose_name="Fecha de revisión")
    revisado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Revisado por",
    )
    # App sin conexión (task 39): el identificador que el celular generó para el envío del
    # resultado. Reenviar el mismo es idempotente; otro sobre un relevamiento ya realizado es
    # un conflicto. La columna es `char(36)` en MySQL/MariaDB (programas.0093).
    uuid_resultado = models.UUIDField(
        null=True,
        blank=True,
        editable=False,
        verbose_name="Identificador del envío del resultado (app)",
    )
    # El formulario «Relevamiento» del tipo que se fijó al asignar (D1). Dice **cuál** formulario
    # corresponde y no congela la versión: se sirve siempre la vigente y la foto de la definición
    # se saca al recibir el resultado (D4). Nulo si el tipo no tiene ese formulario (D3).
    diseno = models.ForeignKey(
        "DisenoFormulario",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Formulario del relevamiento",
    )
    # Quienes lo tuvieron asignado antes de una reasignación: a ellos la app les contesta
    # «se reasignó» (409) en vez del 404 de lo ajeno, que no dice si existe.
    agentes_anteriores = models.ManyToManyField(
        User,
        blank=True,
        related_name="+",
        verbose_name="Agentes asignados antes",
    )

    class Meta:
        verbose_name = "Relevamiento edilicio"
        verbose_name_plural = "Relevamientos edilicios"
        ordering = ["-fecha_vencimiento", "-id"]
        constraints = [
            # Lo realizado tiene resultado, fecha y autor; lo que no, no tiene criticidad.
            # Sin enumerar la escala: cambiarla no tiene que tocar la base.
            models.CheckConstraint(
                condition=~models.Q(estado="REALIZADA")
                | (
                    ~models.Q(criticidad="")
                    & models.Q(realizada_en__isnull=False)
                    & models.Q(realizada_por__isnull=False)
                ),
                name="inspeccion_realizada_con_resultado",
            ),
            models.CheckConstraint(
                condition=models.Q(estado="REALIZADA") | models.Q(criticidad=""),
                name="inspeccion_sin_realizar_sin_criticidad",
            ),
            models.CheckConstraint(
                condition=~models.Q(estado="CANCELADA") | ~models.Q(motivo_cancelacion=""),
                name="inspeccion_cancelada_con_motivo",
            ),
        ]
        indexes = [
            # «La última realizada de cada edificio» (semáforo de la task 40) y la solapa P19.
            models.Index(fields=["edificio", "estado", "realizada_en"]),
            # «Mis tareas» del agente en la app.
            models.Index(fields=["asignado_a", "estado"]),
        ]

    def __str__(self):
        return f"Relevamiento {self.pk} · {self.edificio}"

    @property
    def en_curso(self):
        return self.estado == self.Estado.ASIGNADA

    def vencida(self, hoy=None):
        """En curso y con el vencimiento pasado. No es un estado: se deriva."""

        hoy = hoy or timezone.localdate()
        return self.en_curso and self.fecha_vencimiento < hoy


class FotoInspeccionQuerySet(models.QuerySet):
    """Sin vías masivas de mutación: la galería es aditiva, igual que `TrazaDispositivoQuerySet`."""

    def update(self, **kwargs):
        raise ValidationError("Las fotos de un relevamiento no se reemplazan: se agrega una nueva.")

    def delete(self):
        raise ValidationError("Las fotos de un relevamiento no se eliminan.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las fotos de un relevamiento no se reemplazan: se agrega una nueva.")


class FotoInspeccionManager(models.Manager.from_queryset(FotoInspeccionQuerySet)):
    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las fotos de un relevamiento no se reemplazan: se agrega una nueva.")


class FotoInspeccion(TimeStamped):
    """Una foto de evidencia de un relevamiento edilicio.

    **Cada carga es una fila nueva y ninguna pisa a otra**: la galería de la solapa
    Infraestructura (P19, task 37) muestra la línea de tiempo de las tandas, y comparar dos
    fechas solo sirve si la anterior sigue ahí. Por eso la fila es inmutable, como
    `TrazaDispositivo`.

    El archivo vive detrás de login con nombre opaco (`core.rutas_media`) y lo sirve
    `core.views.media` con la misma regla de alcance que la inspección.
    """

    inspeccion = models.ForeignKey(
        InspeccionEdificio,
        on_delete=models.PROTECT,
        related_name="fotos",
        verbose_name="Relevamiento",
    )
    archivo = models.FileField(upload_to=ruta_foto_inspeccion, validators=[validar_foto], verbose_name="Foto")
    descripcion = models.CharField(max_length=120, blank=True, verbose_name="Descripción")
    cargada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Cargada por",
    )
    # App sin conexión (task 39): el identificador que el celular generó para esta foto.
    # Reenviarla devuelve la misma fila. Único sobre columna anulable (no un
    # `UniqueConstraint` condicional, que MySQL/MariaDB no tienen); `char(36)` por MariaDB.
    uuid_cliente = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="Identificador de la foto (app)",
    )

    objects = FotoInspeccionManager()

    class Meta:
        verbose_name = "Foto de relevamiento edilicio"
        verbose_name_plural = "Fotos de relevamientos edilicios"
        ordering = ["creado", "id"]

    def __str__(self):
        return f"Foto {self.pk} · relevamiento {self.inspeccion_id}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Las fotos de un relevamiento no se reemplazan: se agrega una nueva.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Las fotos de un relevamiento no se eliminan.")


class TrazaInspeccionQuerySet(models.QuerySet):
    """Solo aditiva, como `TrazaDispositivoQuerySet`: lo que pasó con un relevamiento no se reescribe."""

    def update(self, **kwargs):
        raise ValidationError("Las trazas de un relevamiento son inmutables.")

    def delete(self):
        raise ValidationError("Las trazas de un relevamiento no se eliminan.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las trazas de un relevamiento son inmutables.")


class TrazaInspeccionManager(models.Manager.from_queryset(TrazaInspeccionQuerySet)):
    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las trazas de un relevamiento son inmutables.")


class TrazaInspeccion(models.Model):
    """Qué pasó con un relevamiento edilicio, quién y cuándo (MVP v2, etapa 3 · #699).

    `InspeccionEdificio` guarda el estado de hoy: reasignar pisa al agente anterior y
    cancelar no dice quién lo hizo. Esta traza es la auditoría que faltaba, una fila por
    cada acción de `programas.services.inspecciones` —asignar, reasignar, cancelar,
    registrar el resultado y sumar una foto—, en la misma transacción que el cambio.

    Cuelga del relevamiento y no del dispositivo: el relevamiento es del edificio, y el
    historial de cada institución que lo ocupa la lee por `Edificio.dispositivos`. El
    `detalle` se escribe legible al momento de la acción (edificio, agente, vencimiento,
    criticidad), así que la línea no cambia si después se renombra algo.
    """

    class Accion(models.TextChoices):
        ASIGNADA = "ASIGNADA", "Relevamiento edilicio asignado"
        REASIGNADA = "REASIGNADA", "Relevamiento edilicio reasignado"
        CANCELADA = "CANCELADA", "Relevamiento edilicio cancelado"
        REALIZADA = "REALIZADA", "Resultado del relevamiento edilicio"
        FOTO = "FOTO", "Foto sumada a un relevamiento edilicio"
        ADJUNTO = "ADJUNTO", "Archivo del formulario sumado a un relevamiento edilicio"
        REVISADA = "REVISADA", "Relevamiento edilicio revisado"

    inspeccion = models.ForeignKey(
        InspeccionEdificio,
        on_delete=models.PROTECT,
        related_name="trazas",
        verbose_name="Relevamiento",
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Usuario",
    )
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    accion = models.CharField(max_length=20, choices=Accion.choices, verbose_name="Acción")
    detalle = models.TextField(blank=True, verbose_name="Detalle")

    objects = TrazaInspeccionManager()

    class Meta:
        verbose_name = "Traza de relevamiento edilicio"
        verbose_name_plural = "Trazas de relevamientos edilicios"
        ordering = ["creado_en", "id"]
        base_manager_name = "objects"
        default_manager_name = "objects"
        indexes = [models.Index(fields=["inspeccion", "creado_en"])]

    def __str__(self):
        return f"{self.get_accion_display()} · relevamiento {self.inspeccion_id}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Las trazas de un relevamiento son inmutables.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Las trazas de un relevamiento no se eliminan.")

"""Entregas de kits de Emergencia y su traza."""

import uuid

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from core.models import TimeStamped
from core.rutas_media import ruta_remito_entrega
from core.validators import validar_foto
from programas.models.emergencia_configuracion import TipoKit


class NumeradorEmergencia(TimeStamped):
    """El contador de una serie de Emergencia en un año: una fila, un número que solo sube.

    Se usa **siempre** con ``select_for_update()`` (``programas.services.emergencia``):
    quien numera bloquea la fila, suma uno y recién entonces da de alta. Nunca
    ``MAX(numero) + 1``, que con dos altas a la vez reparte el mismo número.
    """

    class Serie(models.TextChoices):
        CASOS = "C", "Casos"
        KITS = "K", "Entregas de kits"

    serie = models.CharField(max_length=1, choices=Serie.choices, verbose_name="Serie")
    anio = models.PositiveSmallIntegerField(verbose_name="Año")
    ultimo = models.PositiveIntegerField(default=0, db_default=0, verbose_name="Último número asignado")

    class Meta:
        verbose_name = "Numerador de Emergencia"
        verbose_name_plural = "Numeradores de Emergencia"
        ordering = ["anio", "serie"]
        constraints = [
            models.UniqueConstraint(fields=["serie", "anio"], name="numerador_emergencia_serie_anio_unico"),
        ]

    def __str__(self):
        return f"Serie {self.serie} · {self.anio}: {self.ultimo}"


class EntregaKit(TimeStamped):
    """Una entrega de insumos de la mesa a un dispositivo: **una entrega, una recepción** (etapa 4).

    Las cantidades son lo que dice un remito. RN-4.6 («no hay stock») quedó **revertida** por el análisis 010
    (RN-010-06): si el tipo de la institución lleva stock, lo recibido se suma al stock de su edificio al recibir
    (``stock.sumar_recepcion_de_kit``); una institución que no lleva stock no se toca. La mesa
    la arma (``PREPARADA``), la marca en camino y el dispositivo confirma qué llegó; lo que
    difiere queda a la vista en cada línea. Toda regla está en ``programas.services.kits``.

    El remito es documentación de la operación del dispositivo: vive detrás de login bajo
    ``emergencia/entregas/<carpeta opaca de la entrega>/`` y lo bajan la mesa y el Equipo
    del dispositivo destino (``core.views.media``, RU-17).
    """

    class Estado(models.TextChoices):
        PREPARADA = "PREPARADA", "Preparada"
        EN_CAMINO = "EN_CAMINO", "En camino"
        RECIBIDA = "RECIBIDA", "Recibida"
        RECIBIDA_CON_DIFERENCIAS = "RECIBIDA_CON_DIFERENCIAS", "Recibida con diferencias"
        CANCELADA = "CANCELADA", "Cancelada"

    class CierreDiferencia(models.TextChoices):
        """Cómo se cerró la diferencia de una recepción (Cambio 586). ``NULL`` = todavía sin cerrar."""

        REPUESTA = "REPUESTA", "Repuesta"
        ACEPTADA = "ACEPTADA", "Aceptada"

    #: Todavía la puede recibir el dispositivo o cancelar la mesa.
    ESTADOS_ABIERTOS = (Estado.PREPARADA, Estado.EN_CAMINO)
    ESTADOS_RECIBIDOS = (Estado.RECIBIDA, Estado.RECIBIDA_CON_DIFERENCIAS)
    #: Desde cuántas horas en camino sin recibir una entrega se considera demorada (Cambio 586). Es la **única**
    #: constante: el aviso a la mesa, el listado y el cálculo de faltante la leen de acá.
    HORAS_PARA_DEMORADA = 48

    numero = models.CharField(max_length=20, unique=True, editable=False, verbose_name="N.° de entrega")
    dispositivo = models.ForeignKey(
        "Dispositivo",
        on_delete=models.PROTECT,
        related_name="entregas_de_kits",
        verbose_name="Dispositivo destino",
    )
    estado = models.CharField(
        max_length=30,
        choices=Estado.choices,
        default=Estado.PREPARADA,
        db_default=Estado.PREPARADA,
        verbose_name="Estado",
    )
    # El edificio del dispositivo al que va la entrega (Cambio 523): con alcance Edificios, solo se ven y se
    # reciben las de sus edificios. NULL (las anteriores, o sin origen) solo lo alcanza quien tiene toda la institución.
    edificio = models.ForeignKey(
        "Edificio",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="entregas_de_kits",
        verbose_name="Edificio destino",
    )
    armada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="entregas_de_kits_armadas",
        verbose_name="Armada por",
    )
    # Nace con la nota de la mesa para el dispositivo; después de la recepción es donde la
    # mesa anota una corrección, con traza (RN-4.5).
    observacion_mesa = models.TextField(blank=True, verbose_name="Observación de la mesa")
    transporte = models.CharField(max_length=120, blank=True, default="", db_default="", verbose_name="Transporte")
    despachada_en = models.DateTimeField(null=True, blank=True, verbose_name="En camino desde")
    recibida_en = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="Recibida")
    recibida_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="entregas_de_kits_recibidas",
        verbose_name="Recibida por",
    )
    observacion_dispositivo = models.TextField(blank=True, verbose_name="Observación del dispositivo")
    remito = models.FileField(
        upload_to=ruta_remito_entrega,
        validators=[validar_foto],
        blank=True,
        verbose_name="Foto del remito",
    )
    repone_a = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reposiciones",
        verbose_name="Repone a",
    )
    motivo_cancelacion = models.CharField(
        max_length=200, blank=True, default="", db_default="", verbose_name="Motivo de la cancelación"
    )
    # El identificador que generó el teléfono para **esta recepción**: reenviarlo devuelve la
    # misma entrega sin reescribir (RN-4.4, RU-16). Único sobre columna anulable y `char(36)`
    # en MySQL/MariaDB (programas.0121); se busca con `core.db.q_uuid_en_texto`.
    uuid_cliente_recepcion = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="Identificador de la recepción (app)",
    )
    # El identificador que nace al abrir «Armar entrega» y viaja oculto hasta «Crear entrega»:
    # volver atrás y reenviar devuelve la misma entrega en vez de armar otra (Cambio 535). Único
    # sobre columna anulable —MySQL y MariaDB admiten varios NULL en un UNIQUE— y `char(36)` en
    # MySQL/MariaDB (programas.0136); se busca con `core.db.q_uuid_en_texto`.
    uuid_cliente = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="Identificador del armado (mesa)",
    )

    # Cierre explícito de la diferencia de una recepción (Cambio 586): repuesta (se armó otra entrega con lo que faltó)
    # o aceptada (con motivo). ``NULL`` mientras no se cierre y en toda entrega sin diferencia. Se escribe solo desde
    # ``programas.services.kits`` con la fila bloqueada: reponer es una sola vez por entrega.
    cierre_diferencia = models.CharField(
        max_length=10,
        choices=CierreDiferencia.choices,
        null=True,
        blank=True,
        editable=False,
        verbose_name="Cierre de la diferencia",
    )
    cierre_diferencia_en = models.DateTimeField(
        null=True, blank=True, editable=False, verbose_name="Diferencia cerrada"
    )
    cierre_diferencia_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        editable=False,
        related_name="entregas_de_kits_con_diferencia_cerrada",
        verbose_name="Diferencia cerrada por",
    )
    cierre_diferencia_motivo = models.CharField(
        max_length=200,
        null=True,
        blank=True,
        editable=False,
        verbose_name="Motivo de la diferencia aceptada",
    )

    class Meta:
        verbose_name = "Entrega de kits"
        verbose_name_plural = "Entregas de kits"
        ordering = ["-creado", "-id"]
        indexes = [
            # Las pendientes de un dispositivo (M3, recepción web) y las solapas de la mesa.
            models.Index(fields=["dispositivo", "estado"]),
            # La logística de E8: `despachada_en >= x OR estado = EN_CAMINO`. Con los dos, *index merge*
            # en vez de recorrer la tabla (EXPLAIN del Cambio 509).
            models.Index(fields=["despachada_en"], name="entrega_kit_despachada_en_idx"),
            models.Index(fields=["estado"], name="entrega_kit_estado_idx"),
            # Lo recibido desde el inicio del evento (A2 de Abastecimiento, E8): sin él, las recibidas de
            # eventos anteriores se recorren enteras (EXPLAIN del Cambio 510).
            models.Index(fields=["recibida_en"], name="entrega_kit_recibida_en_idx"),
        ]

    def __str__(self):
        return f"Entrega {self.numero}"

    @staticmethod
    def formatear_numero(anio, correlativo):
        """«2026-K-000031»: el año, la serie de kits y el correlativo con seis dígitos."""

        return f"{anio}-K-{correlativo:06d}"

    @property
    def abierta(self):
        return self.estado in self.ESTADOS_ABIERTOS

    @property
    def recibida(self):
        return self.estado in self.ESTADOS_RECIBIDOS

    @property
    def diferencia_sin_cerrar(self):
        """Recibida con diferencias y todavía sin reponer ni aceptar."""

        return self.estado == self.Estado.RECIBIDA_CON_DIFERENCIAS and self.cierre_diferencia is None

    @property
    def carpeta_media(self):
        """La carpeta de su remito bajo ``emergencia/entregas/``: opaca y estable."""

        if self.pk is None:
            raise ValueError("Una entrega sin guardar no tiene carpeta de archivos.")
        return uuid.uuid5(uuid.NAMESPACE_OID, f"chaco.emergencia.entrega.{self.pk}").hex


class LineaEntrega(TimeStamped):
    """Un ítem de una entrega: cuánto salió y cuánto llegó (RN-4.1, RN-4.3).

    ``unidad`` y ``nombre`` se **copian** del catálogo al crear la entrega: si después el catálogo
    cambia la unidad o el nombre del ítem, la entrega vieja no cambia de significado (04 §10).
    Un ítem ya usado en alguna entrega no cambia de nombre ni de unidad (el servicio lo impide);
    ``nombre`` es ``NULL`` solo en lo que se creó antes de que existiera la columna y lo que la
    migración de datos no alcanzó: ahí vale el del ítem.
    ``cantidad_recibida`` es ``NULL`` hasta que el dispositivo confirma la recepción.
    """

    entrega = models.ForeignKey(
        EntregaKit,
        on_delete=models.PROTECT,
        related_name="lineas",
        verbose_name="Entrega",
    )
    item = models.ForeignKey(
        TipoKit,
        on_delete=models.PROTECT,
        related_name="lineas_de_entrega",
        verbose_name="Ítem",
    )
    nombre = models.CharField(
        max_length=80,
        null=True,
        blank=True,
        verbose_name="Nombre del ítem",
        help_text="Cómo se llamaba el ítem cuando salió. Las entregas viejas lo traen de su ítem (``nombre_visible``).",
    )
    unidad = models.CharField(max_length=30, verbose_name="Unidad")
    cantidad_enviada = models.PositiveIntegerField(validators=[MinValueValidator(1)], verbose_name="Cantidad enviada")
    cantidad_recibida = models.PositiveIntegerField(null=True, blank=True, verbose_name="Cantidad recibida")

    class Meta:
        verbose_name = "Línea de entrega de kits"
        verbose_name_plural = "Líneas de entregas de kits"
        ordering = ["entrega_id", "id"]
        constraints = [
            models.UniqueConstraint(fields=["entrega", "item"], name="linea_entrega_item_unico_por_entrega"),
            models.CheckConstraint(condition=models.Q(cantidad_enviada__gte=1), name="linea_entrega_enviada_positiva"),
        ]

    def __str__(self):
        return f"{self.nombre_visible} × {self.cantidad_enviada} · entrega {self.entrega.numero}"

    @property
    def nombre_visible(self):
        """El nombre con el que salió el ítem; sin copia, el del catálogo (``item`` tiene que venir leído)."""

        return self.nombre or self.item.nombre

    @property
    def diferencia(self):
        """``recibida − enviada``, o ``None`` si todavía no se recibió."""

        if self.cantidad_recibida is None:
            return None
        return self.cantidad_recibida - self.cantidad_enviada


class TrazaEntregaQuerySet(models.QuerySet):
    """Evita vías masivas de mutación para una auditoría solo-aditiva."""

    def update(self, **kwargs):
        raise ValidationError("Las trazas de una entrega son inmutables.")

    def delete(self):
        raise ValidationError("Las trazas de una entrega no se eliminan.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las trazas de una entrega son inmutables.")


class TrazaEntregaManager(models.Manager.from_queryset(TrazaEntregaQuerySet)):
    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Las trazas de una entrega son inmutables.")


class TrazaEntrega(models.Model):
    """Historial inmutable de una entrega de kits: una fila por cada cosa que le pasó (RN-4.9).

    El mismo esquema que ``TrazaCaso``, en un modelo aparte para no mezclar FKs. No hereda
    ``TimeStamped``: una fila que no se modifica no tiene ``modificado``. ``accion`` va sin
    ``choices`` por el mismo motivo que allá.
    """

    class Accion(models.TextChoices):
        CREADA = "CREADA", "Entrega armada"
        EN_CAMINO = "EN_CAMINO", "Marcada en camino"
        CANCELADA = "CANCELADA", "Cancelada"
        RECIBIDA = "RECIBIDA", "Recibida"
        OBSERVADA = "OBSERVADA", "Observación de la mesa"
        DIFERENCIA_REPUESTA = "DIFERENCIA_REPUESTA", "Diferencia repuesta"
        DIFERENCIA_ACEPTADA = "DIFERENCIA_ACEPTADA", "Diferencia aceptada"
        DIFERENCIA_REABIERTA = "DIFERENCIA_REABIERTA", "Diferencia reabierta"

    entrega = models.ForeignKey(
        EntregaKit,
        on_delete=models.PROTECT,
        related_name="trazas",
        verbose_name="Entrega",
    )
    usuario = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="trazas_entregas_de_kits",
        verbose_name="Usuario",
    )
    creado_en = models.DateTimeField(auto_now_add=True, verbose_name="Fecha")
    accion = models.CharField(max_length=40, verbose_name="Acción")
    estado_anterior = models.CharField(max_length=30, blank=True, verbose_name="Estado anterior")
    estado_nuevo = models.CharField(max_length=30, blank=True, verbose_name="Estado nuevo")
    detalle = models.TextField(blank=True, verbose_name="Detalle")
    objects = TrazaEntregaManager()

    class Meta:
        verbose_name = "Traza de entrega de kits"
        verbose_name_plural = "Trazas de entregas de kits"
        ordering = ["creado_en", "id"]
        base_manager_name = "objects"
        default_manager_name = "objects"

    def __str__(self):
        return f"Entrega {self.entrega.numero} · {self.accion_legible}"

    @property
    def accion_legible(self):
        try:
            return self.Accion(self.accion).label
        except ValueError:
            return self.accion

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Las trazas de una entrega son inmutables.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Las trazas de una entrega no se eliminan.")


# Viven en su módulo; se importan al final para que `programas.models` los exponga: apariencia del link público
# (análisis 011), importación de personas por Excel (análisis #1470) y stock de insumos (análisis 010).

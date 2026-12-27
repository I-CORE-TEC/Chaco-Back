"""Diseño de formularios configurables y sus respuestas."""

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

from core.models import TimeStamped
from core.rutas_media import ruta_formulario_dispositivo, ruta_formulario_estadia
from core.validators import validar_adjunto
from programas.models.becas import CanalFormulario
from programas.models.bitacora import InspeccionEdificio
from programas.models.convocatorias import Convocatoria
from programas.models.dispositivos import Dispositivo, Edificio, TipoDispositivo
from programas.models.estadias import Estadia
from programas.models.requisitos import GrupoRequisito, PreguntaGlobal, RequisitoNativo
from programas.validadores import validar_condicion_json

# ---------------------------------------------------------------------------
# Diseño del formulario por convocatoria (Cambio 58, RN-1..RN-3)
# ---------------------------------------------------------------------------


class MomentoFormulario(models.TextChoices):
    """En qué momento de la operación de un dispositivo se completa un formulario
    de su tipo (P17). Un tipo tiene a lo sumo uno por momento."""

    CREAR_DISPOSITIVO = "crear_dispositivo", "Crear dispositivo"
    # Lo responde cada institución sobre el edificio que crea, vincula o edita (Cambio 625).
    CREAR_EDIFICIO = "crear_edificio", "Crear edificio"
    INGRESO = "ingreso", "Ingreso de persona"
    ASIGNACION_PLAZA = "asignacion_plaza", "Asignación de plaza"
    NOVEDADES_TURNO = "novedades_turno", "Novedades del turno"
    EGRESO = "egreso", "Egreso"
    TRASLADO = "traslado", "Traslado"
    # El relevamiento edilicio que el territorial completa en la app de campo (Cambio 385).
    RELEVAMIENTO = "relevamiento", "Relevamiento"
    PROPIO = "propio", "Propio"


class DisenoFormulario(TimeStamped):
    """El formulario que ve la persona en una convocatoria: un **orden sobre el
    catálogo vivo** (RN-1) con grupos, textos, condiciones y campos propios.

    Nunca falta un requisito del catálogo ni sobra uno borrado: se genera por
    defecto desde la herencia al abrirlo por primera vez y se reconcilia cada
    vez que se sirve (``programas.services.diseno``). Cada guardado sube
    ``version``; cada caso guarda la foto de la definición que respondió (D3),
    así un caso viejo nunca se reinterpreta con un diseño posterior.

    **Dos dueños, un motor.** El dueño es la convocatoria (Becas) **o** un tipo de
    dispositivo con su ``momento`` (P17), nunca los dos. El de un tipo no hereda
    catálogo: nace vacío y se arma con grupos, textos, campos propios y condiciones.
    """

    convocatoria = models.OneToOneField(
        Convocatoria,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="diseno",
        verbose_name="Convocatoria",
    )
    tipo_dispositivo = models.ForeignKey(
        TipoDispositivo,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="formularios",
        verbose_name="Tipo de dispositivo",
    )
    momento = models.CharField(
        max_length=30,
        choices=MomentoFormulario.choices,
        blank=True,
        default="",
        db_default="",
        verbose_name="Momento",
    )
    version = models.PositiveIntegerField(default=1, verbose_name="Versión")
    actualizado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Actualizado por",
    )
    # #339: lo que se borró del catálogo desde la última reconciliación. El ítem se va
    # con CASCADE (DAT-01) antes de que `reconciliar` lo vea, así que la señal
    # `pre_delete` deja acá qué era —{clave, titulo, padre, dependientes}— para que el
    # aviso lo nombre y el grupo automático vacío se limpie. `reconciliar` lo vacía.
    bajas_pendientes = models.JSONField(null=True, blank=True, verbose_name="Bajas del catálogo sin avisar")
    # Solo los formularios de un tipo (P17): uno con respuestas no se borra, se da de baja.
    # Deja de pedirse, lo respondido se sigue mostrando y «Reactivar» lo vuelve tal cual.
    dado_de_baja_en = models.DateTimeField(null=True, blank=True, verbose_name="Dado de baja el")

    class Meta:
        verbose_name = "Diseño de formulario"
        verbose_name_plural = "Diseños de formulario"
        constraints = [
            # Exactamente un dueño; el momento va lleno si y solo si el dueño es el tipo.
            models.CheckConstraint(
                condition=(
                    models.Q(convocatoria__isnull=False, tipo_dispositivo__isnull=True, momento="")
                    | (models.Q(convocatoria__isnull=True, tipo_dispositivo__isnull=False) & ~models.Q(momento=""))
                ),
                name="diseno_un_solo_dueno",
            ),
            # Sin `condition=`, a propósito (no existe en MySQL/MariaDB): los diseños de
            # convocatoria llevan `tipo_dispositivo` NULL y los NULL no chocan entre sí.
            models.UniqueConstraint(fields=["tipo_dispositivo", "momento"], name="uniq_diseno_tipo_momento"),
        ]

    def __str__(self):
        if self.tipo_dispositivo_id:
            return f"{self.get_momento_display()} de {self.tipo_dispositivo} · v{self.version}"
        return f"Formulario de {self.convocatoria} · v{self.version}"

    def tocar(self, usuario=None):
        """Cada guardado del constructor es una versión nueva (D8). El
        incremento va en la base (``F``): dos operadores a la vez no pierden
        una versión."""
        campos = {"version": models.F("version") + 1, "modificado": timezone.now()}
        if usuario is not None:
            campos["actualizado_por"] = usuario
        type(self).objects.filter(pk=self.pk).update(**campos)
        self.refresh_from_db(fields=["version", "actualizado_por", "modificado"])


class ItemDiseno(TimeStamped):
    """Un ítem del diseño: grupo (contenedor con título), campo (del catálogo o
    propio de la convocatoria) o texto (párrafo informativo). RN-2: el
    catálogo es dueño de texto, tipo, opciones, presentación, obligatorio y
    canal del requisito; el diseño es dueño de orden, grupo, condición y una
    etiqueta opcional. Los campos propios (D2) tienen todo acá, en ``propio``.
    """

    class Tipo(models.TextChoices):
        GRUPO = "grupo", "Grupo"
        CAMPO = "campo", "Campo"
        TEXTO = "texto", "Texto"

    diseno = models.ForeignKey(
        DisenoFormulario,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Diseño",
    )
    tipo = models.CharField(max_length=10, choices=Tipo.choices, verbose_name="Tipo de ítem")
    # Clave estable del ítem: ``g-…`` grupos, ``pg-<pk>`` preguntas generales,
    # ``rn-<pk>`` requisitos, ``cp-…`` campos propios, ``t-…`` textos. Es la
    # clave de la respuesta en el caso y de la fuente en una condición.
    clave = models.CharField(max_length=60, verbose_name="Clave")
    padre = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="hijos",
        verbose_name="Grupo contenedor",
    )
    orden = models.PositiveIntegerField(default=0, verbose_name="Orden")
    # Sobreescribe el texto del catálogo (campos) o es el título (grupos).
    etiqueta = models.CharField(max_length=240, blank=True, verbose_name="Etiqueta")
    subtitulo = models.CharField(max_length=240, blank=True, verbose_name="Subtítulo")
    # Párrafo de los ítems TEXTO (texto plano; los links se detectan al mostrar, D13).
    texto = models.TextField(blank=True, verbose_name="Texto")
    # RED-40: ver la nota de `GrupoRequisito.condicion_defecto`.
    condicion = models.JSONField(
        null=True,
        blank=True,
        validators=[validar_condicion_json],
        verbose_name="Condición",
    )
    # Canal de los grupos y de los campos propios; los del catálogo usan el suyo.
    canal = models.CharField(
        max_length=10,
        choices=CanalFormulario.choices,
        default=CanalFormulario.AMBOS,
        verbose_name="Se pide en",
    )
    pregunta = models.ForeignKey(
        PreguntaGlobal,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Requisito general",
    )
    requisito = models.ForeignKey(
        RequisitoNativo,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Requisito nativo",
    )
    grupo_catalogo = models.ForeignKey(
        GrupoRequisito,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Grupo del catálogo",
    )
    # Campo propio de la convocatoria: {texto, tipo, opciones, presentacion, obligatorio}.
    propio = models.JSONField(null=True, blank=True, verbose_name="Campo propio")
    # Grupo repetible (#1493): ``{etiqueta_fila, texto_boton}`` si el grupo es un loop
    # —la persona responde sus preguntas una vez por fila—; ``None`` para un grupo común.
    # Solo un grupo propio del diseño puede serlo (RN-L3).
    repeticion = models.JSONField(null=True, blank=True, verbose_name="Repetible")

    class Meta:
        verbose_name = "Ítem del diseño"
        verbose_name_plural = "Ítems del diseño"
        ordering = ["orden", "id"]
        constraints = [
            models.UniqueConstraint(fields=["diseno", "clave"], name="uniq_item_diseno_clave"),
        ]
        indexes = [models.Index(fields=["diseno", "padre", "orden"], name="prog_item_diseno_orden_idx")]

    def __str__(self):
        return f"{self.get_tipo_display()} {self.clave}"

    @property
    def es_grupo(self):
        return self.tipo == self.Tipo.GRUPO

    @property
    def es_campo(self):
        return self.tipo == self.Tipo.CAMPO

    @property
    def es_texto(self):
        return self.tipo == self.Tipo.TEXTO

    @property
    def es_propio(self):
        return self.es_campo and self.propio is not None

    @property
    def es_repetible(self):
        return self.es_grupo and isinstance(self.repeticion, dict)

    @property
    def objeto_catalogo(self):
        return self.pregunta if self.pregunta_id else (self.requisito if self.requisito_id else None)

    @property
    def canal_efectivo(self):
        """El canal lo decide el catálogo para sus requisitos (RN-2)."""
        objeto = self.objeto_catalogo
        return objeto.canal if objeto is not None else self.canal

    @property
    def titulo(self):
        """Lo que ve la persona: la etiqueta del diseño o el texto del catálogo."""
        if self.etiqueta:
            return self.etiqueta
        if self.es_grupo:
            return self.grupo_catalogo.nombre if self.grupo_catalogo_id else ""
        objeto = self.objeto_catalogo
        if objeto is not None:
            return objeto.texto
        return (self.propio or {}).get("texto", "")

    def se_pide_en(self, canal):
        """¿Este ítem entra en ``canal``? (``None`` = todos)."""
        if not canal:
            return True
        return self.canal_efectivo in (CanalFormulario.AMBOS, canal)


class RespuestasDeFormulario(TimeStamped):
    """Lo que se respondió en un formulario de un tipo de dispositivo (P17), con la
    **foto** de la definición que se tenía delante y su ``version``, como
    ``Formulario.definicion``/``respuestas`` de Becas: lo respondido nunca se
    reinterpreta con un diseño posterior.

    Abstracta: cada momento tiene su modelo concreto con **su** dueño y su restricción
    única (el alta, por dispositivo; el ingreso, por estadía…). Una sola tabla con una
    FK anulable por momento no podría decir «una por dispositivo» para el alta: en
    MySQL/MariaDB los NULL no chocan en un UNIQUE y la restricción condicional no
    existe. El servicio (`programas.services.respuestas_dispositivo`) trabaja sobre
    cualquiera de ellas.

    ``respuestas`` es ``{clave: valor}``. Al guardar con un diseño nuevo, una clave que
    el diseño ya no tiene **no se borra**: queda en ``respuestas`` y su definición en
    ``anteriores`` (``{clave: {"campo": …, "version": n}}``), para poder leerla.
    """

    diseno = models.ForeignKey(
        DisenoFormulario,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Formulario",
    )
    definicion = models.JSONField(default=dict, verbose_name="Foto de la definición")
    version = models.PositiveIntegerField(default=1, verbose_name="Versión respondida")
    respuestas = models.JSONField(default=dict, blank=True, verbose_name="Respuestas")
    anteriores = models.JSONField(default=dict, blank=True, verbose_name="Campos de versiones anteriores")
    actualizado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Actualizado por",
    )

    class Meta:
        abstract = True


class RespuestasAltaDispositivo(RespuestasDeFormulario):
    """Las respuestas del formulario «Crear dispositivo» de un dispositivo: una fila
    por (dispositivo, formulario). Cambiar el tipo del dispositivo deja la fila del
    tipo anterior como estaba y abre otra."""

    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.CASCADE,
        related_name="respuestas_alta",
        verbose_name="Dispositivo",
    )

    class Meta:
        verbose_name = "Respuestas del alta de un dispositivo"
        verbose_name_plural = "Respuestas del alta de dispositivos"
        constraints = [
            models.UniqueConstraint(fields=["dispositivo", "diseno"], name="uniq_respuestas_alta_dispositivo_diseno"),
        ]

    def __str__(self):
        return f"Alta de {self.dispositivo_id} · v{self.version}"


class AdjuntoRespuestaAlta(TimeStamped):
    """Un archivo respondido en un campo ARCHIVO del formulario «Crear dispositivo».
    Con varias filas para la misma clave vale la más nueva."""

    respuestas = models.ForeignKey(
        RespuestasAltaDispositivo,
        on_delete=models.CASCADE,
        related_name="adjuntos",
        verbose_name="Respuestas",
    )
    clave = models.CharField(max_length=60, verbose_name="Clave del campo")
    # Grupo repetible (#1493): el ``_fila`` de la respuesta a la que pertenece el archivo
    # cuando el campo está dentro de un loop; vacío para un campo suelto. Es el id estable
    # de la fila, no su posición: quitar otra fila no corre el archivo.
    fila = models.CharField(max_length=36, blank=True, default="", db_default="", verbose_name="Fila del loop")
    archivo = models.FileField(upload_to=ruta_formulario_dispositivo, verbose_name="Archivo")

    class Meta:
        verbose_name = "Archivo del alta de un dispositivo"
        verbose_name_plural = "Archivos del alta de dispositivos"
        ordering = ["-creado", "-id"]

    def __str__(self):
        return f"{self.clave} de {self.respuestas_id}"


class RespuestasAltaEdificio(RespuestasDeFormulario):
    """Lo que una institución respondió en el formulario «Crear edificio» de su tipo sobre un
    edificio: una fila por (edificio, institución, formulario). En un predio compartido cada
    institución tiene la suya (Cambio 625); desvincularse no la borra."""

    edificio = models.ForeignKey(
        Edificio,
        on_delete=models.CASCADE,
        related_name="respuestas_alta",
        verbose_name="Edificio",
    )
    dispositivo = models.ForeignKey(
        Dispositivo,
        on_delete=models.CASCADE,
        related_name="respuestas_edificios",
        verbose_name="Institución",
    )

    class Meta:
        verbose_name = "Respuestas del alta de un edificio"
        verbose_name_plural = "Respuestas del alta de edificios"
        constraints = [
            models.UniqueConstraint(
                fields=["edificio", "dispositivo", "diseno"], name="uniq_respuestas_edificio_disp_diseno"
            ),
        ]

    def __str__(self):
        return f"Edificio {self.edificio_id} · institución {self.dispositivo_id} · v{self.version}"


class AdjuntoRespuestaAltaEdificio(TimeStamped):
    """Un archivo respondido en un campo ARCHIVO del formulario «Crear edificio». Con varias
    filas para la misma clave vale la más nueva. Mismo prefijo de `/media/` que el de «Crear
    dispositivo»: la regla de acceso la decide `core.views.media`."""

    respuestas = models.ForeignKey(
        RespuestasAltaEdificio,
        on_delete=models.CASCADE,
        related_name="adjuntos",
        verbose_name="Respuestas",
    )
    clave = models.CharField(max_length=60, verbose_name="Clave del campo")
    # Grupo repetible (#1493): el ``_fila`` de la respuesta a la que pertenece el archivo
    # cuando el campo está dentro de un loop; vacío para un campo suelto. Es el id estable
    # de la fila, no su posición: quitar otra fila no corre el archivo.
    fila = models.CharField(max_length=36, blank=True, default="", db_default="", verbose_name="Fila del loop")
    archivo = models.FileField(upload_to=ruta_formulario_dispositivo, verbose_name="Archivo")

    class Meta:
        verbose_name = "Archivo del alta de un edificio"
        verbose_name_plural = "Archivos del alta de edificios"
        ordering = ["-creado", "-id"]

    def __str__(self):
        return f"{self.clave} de {self.respuestas_id}"


class RespuestasIngresoEstadia(RespuestasDeFormulario):
    """Lo respondido en el formulario «Ingreso» del tipo al alojar a una persona: una fila por
    (estadía, formulario). Se escribe en la transacción del ingreso; la estadía no cambia."""

    estadia = models.ForeignKey(
        Estadia,
        on_delete=models.CASCADE,
        related_name="respuestas_ingreso",
        verbose_name="Estadía",
    )

    class Meta:
        verbose_name = "Respuestas del ingreso de una estadía"
        verbose_name_plural = "Respuestas del ingreso de estadías"
        constraints = [
            models.UniqueConstraint(fields=["estadia", "diseno"], name="uniq_respuestas_ingreso_estadia_diseno"),
        ]

    def __str__(self):
        return f"Ingreso de la estadía {self.estadia_id} · v{self.version}"


class AdjuntoRespuestaIngreso(TimeStamped):
    """Un archivo respondido en un campo ARCHIVO del formulario de ingreso. Con varias filas
    para la misma clave vale la más nueva."""

    respuestas = models.ForeignKey(
        RespuestasIngresoEstadia,
        on_delete=models.CASCADE,
        related_name="adjuntos",
        verbose_name="Respuestas",
    )
    clave = models.CharField(max_length=60, verbose_name="Clave del campo")
    # Grupo repetible (#1493): el ``_fila`` de la respuesta a la que pertenece el archivo
    # cuando el campo está dentro de un loop; vacío para un campo suelto. Es el id estable
    # de la fila, no su posición: quitar otra fila no corre el archivo.
    fila = models.CharField(max_length=36, blank=True, default="", db_default="", verbose_name="Fila del loop")
    archivo = models.FileField(upload_to=ruta_formulario_estadia, verbose_name="Archivo")

    class Meta:
        verbose_name = "Archivo del ingreso de una estadía"
        verbose_name_plural = "Archivos del ingreso de estadías"
        ordering = ["-creado", "-id"]

    def __str__(self):
        return f"{self.clave} de {self.respuestas_id}"


class RespuestasEgresoEstadia(RespuestasDeFormulario):
    """Lo respondido en el formulario «Egreso» del tipo al dar de baja a una persona: una fila
    por (estadía, formulario)."""

    estadia = models.ForeignKey(
        Estadia,
        on_delete=models.CASCADE,
        related_name="respuestas_egreso",
        verbose_name="Estadía",
    )

    class Meta:
        verbose_name = "Respuestas del egreso de una estadía"
        verbose_name_plural = "Respuestas del egreso de estadías"
        constraints = [
            models.UniqueConstraint(fields=["estadia", "diseno"], name="uniq_respuestas_egreso_estadia_diseno"),
        ]

    def __str__(self):
        return f"Egreso de la estadía {self.estadia_id} · v{self.version}"


class AdjuntoRespuestaEgreso(TimeStamped):
    """Un archivo respondido en un campo ARCHIVO del formulario de egreso."""

    respuestas = models.ForeignKey(
        RespuestasEgresoEstadia,
        on_delete=models.CASCADE,
        related_name="adjuntos",
        verbose_name="Respuestas",
    )
    clave = models.CharField(max_length=60, verbose_name="Clave del campo")
    # Grupo repetible (#1493): el ``_fila`` de la respuesta a la que pertenece el archivo
    # cuando el campo está dentro de un loop; vacío para un campo suelto. Es el id estable
    # de la fila, no su posición: quitar otra fila no corre el archivo.
    fila = models.CharField(max_length=36, blank=True, default="", db_default="", verbose_name="Fila del loop")
    archivo = models.FileField(upload_to=ruta_formulario_estadia, verbose_name="Archivo")

    class Meta:
        verbose_name = "Archivo del egreso de una estadía"
        verbose_name_plural = "Archivos del egreso de estadías"
        ordering = ["-creado", "-id"]

    def __str__(self):
        return f"{self.clave} de {self.respuestas_id}"


class RespuestasRelevamiento(RespuestasDeFormulario):
    """Lo que el territorial respondió en el formulario «Relevamiento» del tipo (Cambio 385).

    Una fila por relevamiento edilicio, creada **al recibir el resultado** con la foto de la
    definición vigente en ese momento (D4). Complementa —no reemplaza— criticidad,
    observaciones y fotos de `InspeccionEdificio`.

    ``version_capturada`` es la versión con la que la app dice haber capturado (opcional); si
    difiere de ``version`` el diseño cambió en el medio y se acepta con una línea en
    ``observaciones_carga`` (como G1-16 de Becas).
    """

    inspeccion = models.OneToOneField(
        InspeccionEdificio,
        on_delete=models.CASCADE,
        related_name="respuestas_formulario",
        verbose_name="Relevamiento",
    )
    version_capturada = models.PositiveIntegerField(null=True, blank=True, verbose_name="Versión capturada por la app")
    observaciones_carga = models.TextField(blank=True, default="", verbose_name="Observaciones de la carga")

    class Meta:
        verbose_name = "Respuestas de un relevamiento edilicio"
        verbose_name_plural = "Respuestas de relevamientos edilicios"

    def __str__(self):
        return f"Relevamiento {self.inspeccion_id} · v{self.version}"


class AdjuntoRespuestaRelevamiento(TimeStamped):
    """Un archivo respondido en un campo ARCHIVO del formulario «Relevamiento».

    Cuelga del **relevamiento** y no de ``RespuestasRelevamiento``: la app sin conexión puede
    mandar el archivo antes que el resultado, y la fila de respuestas todavía no existe. Con
    varias filas para la misma clave vale la más nueva. ``uuid_cliente`` hace idempotente el
    reenvío; es un ``unique`` sobre una columna anulable (no un ``UniqueConstraint``
    condicional, que MySQL/MariaDB no tienen).
    """

    inspeccion = models.ForeignKey(
        InspeccionEdificio,
        on_delete=models.CASCADE,
        related_name="adjuntos_formulario",
        verbose_name="Relevamiento",
    )
    clave = models.CharField(max_length=60, verbose_name="Clave del campo")
    # Grupo repetible (#1493): el ``_fila`` de la respuesta a la que pertenece el archivo
    # cuando el campo está dentro de un loop; vacío para un campo suelto. Es el id estable
    # de la fila, no su posición: quitar otra fila no corre el archivo.
    fila = models.CharField(max_length=36, blank=True, default="", db_default="", verbose_name="Fila del loop")
    archivo = models.FileField(
        upload_to=ruta_formulario_dispositivo, validators=[validar_adjunto], verbose_name="Archivo"
    )
    cargado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Cargado por",
    )
    uuid_cliente = models.UUIDField(
        null=True,
        blank=True,
        unique=True,
        editable=False,
        verbose_name="Identificador del archivo (app)",
    )

    class Meta:
        verbose_name = "Archivo de un relevamiento edilicio"
        verbose_name_plural = "Archivos de relevamientos edilicios"
        ordering = ["-creado", "-id"]

    def __str__(self):
        return f"{self.clave} de {self.inspeccion_id}"

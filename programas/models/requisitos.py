"""Preguntas y requisitos que se piden en una convocatoria."""

import uuid

from django.core.exceptions import ValidationError
from django.db import models

from core.models import TimeStamped
from programas.models.becas import (
    VINCULOS_LEGAJO,
    CanalFormulario,
    OrigenRequisito,
    PresentacionCampo,
    ProgramaSiis,
    Segmento,
    Subsegmento,
    TipoCampo,
)
from programas.validadores import validar_condicion_json


class GrupoRequisito(TimeStamped):
    """Grupo de requisitos generales (Cambio 58, RN-3). Es lo que la persona ve
    como sección con título; en el constructor es el contenedor de los campos.

    Los protegidos (Datos personales, Contacto, Apoderado) vienen sembrados por
    ``seed_becas``: se renombran, ordenan y condicionan, pero no se borran.
    ``condicion_defecto`` es la condición con la que el grupo entra a cada
    diseño nuevo (el Apoderado nace con «edad < 18», la regla de hoy).
    """

    clave = models.SlugField(max_length=60, unique=True, verbose_name="Clave")
    nombre = models.CharField(max_length=120, verbose_name="Nombre")
    subtitulo = models.CharField(max_length=240, blank=True, verbose_name="Subtítulo")
    orden = models.PositiveIntegerField(default=0, verbose_name="Orden")
    protegido = models.BooleanField(default=False, verbose_name="Protegido")
    # RED-40: la forma del JSON la valida el modelo. Un operador que el motor no
    # conoce no falla al evaluar: devuelve False, y el grupo condicionado queda
    # escondido para siempre sin que nadie se entere.
    condicion_defecto = models.JSONField(
        null=True,
        blank=True,
        validators=[validar_condicion_json],
        verbose_name="Condición por defecto",
    )
    canal = models.CharField(
        max_length=10,
        choices=CanalFormulario.choices,
        default=CanalFormulario.AMBOS,
        verbose_name="Se pide en",
    )

    class Meta:
        verbose_name = "Grupo de requisitos"
        verbose_name_plural = "Grupos de requisitos"
        ordering = ["orden", "id"]

    def __str__(self):
        return self.nombre

    def save(self, *args, **kwargs):
        if not self.clave:
            self.clave = f"grupo-{uuid.uuid4().hex[:8]}"
        super().save(*args, **kwargs)


class PreguntaGlobal(TimeStamped):
    """Requisito general: aplica a todos los formularios. Desde el Cambio 58 se
    agrupa y puede ser una pregunta (respuesta al caso), un campo del legajo de
    la persona o un campo del apoderado. Los adjuntos obligatorios fijos se
    modelan como tipo ARCHIVO."""

    texto = models.CharField(max_length=500, verbose_name="Texto")
    tipo = models.CharField(max_length=20, choices=TipoCampo.choices, verbose_name="Tipo de campo")
    grupo = models.ForeignKey(
        GrupoRequisito,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="preguntas",
        verbose_name="Grupo",
    )
    origen = models.CharField(
        max_length=20,
        choices=OrigenRequisito.choices,
        default=OrigenRequisito.PREGUNTA,
        verbose_name="Origen",
    )
    # Nombre del campo del legajo (o del apoderado) al que está vinculado; vacío
    # para las preguntas. Con ``origen`` identifica a los protegidos.
    vinculo = models.CharField(max_length=60, blank=True, verbose_name="Campo vinculado")
    protegido = models.BooleanField(default=False, verbose_name="Protegido")
    canal = models.CharField(
        max_length=10,
        choices=CanalFormulario.choices,
        default=CanalFormulario.AMBOS,
        verbose_name="Se pide en",
    )
    opciones = models.JSONField(
        null=True,
        blank=True,
        verbose_name="Opciones",
        help_text="Lista de strings; solo para SELECTOR / SELECTOR_MULTIPLE.",
    )
    presentacion = models.CharField(
        max_length=20,
        choices=PresentacionCampo.choices,
        default=PresentacionCampo.LISTA,
        blank=True,
        verbose_name="Presentación",
        help_text="Solo para Selector / Selector múltiple: cómo elige la persona entre las opciones.",
    )
    activo = models.BooleanField(
        default=True,
        db_index=True,
        verbose_name="Activo",
        help_text="Si está inactivo no aparece en el formulario.",
    )
    orden = models.PositiveIntegerField(default=0, verbose_name="Orden")
    obligatorio = models.BooleanField(default=True, verbose_name="Obligatorio")

    class DestinoSiis(models.TextChoices):
        """Campo del alta de beneficiarios en SIIS que alimenta la respuesta.

        Las preguntas del constructor no tienen semántica: solo texto y tipo. Este
        rol es lo que permite armar el payload sin depender del texto de la
        pregunta. Los valores son los nombres de campo del manual v4.2, salvo
        ``calle_altura``, que se parte en calle/número/piso/dpto.
        """

        PROVINCIA_ACTUAL = "prov_actual", "Provincia del domicilio"
        LOCALIDAD_ACTUAL = "loc_actual", "Localidad del domicilio"
        BARRIO = "barrio_actual", "Barrio"
        CALLE_ALTURA = "calle_altura", "Calle y altura (piso, dpto)"
        ESTADO_CIVIL = "est_civil", "Estado civil"
        PROVINCIA_NACIMIENTO = "prov_nacim", "Provincia de nacimiento"
        LOCALIDAD_NACIMIENTO = "loc_nacim", "Localidad de nacimiento"

    destino_siis = models.CharField(
        max_length=20,
        choices=DestinoSiis.choices,
        blank=True,
        default="",
        db_index=True,
        verbose_name="Este dato alimenta a SIIS como",
        help_text=(
            "Con qué campo del alta de beneficiarios en SIIS se corresponde la respuesta. "
            "Una sola pregunta activa por destino."
        ),
    )

    class FuenteOpciones(models.TextChoices):
        """Catálogo de ``core`` del que salen las opciones de un SELECTOR
        (Cambio 418). Con fuente no se guardan opciones fijas: el catálogo
        geográfico tiene 8779 localidades y no entra en un JSON por pregunta."""

        PROVINCIA = "provincia", "Provincia (catálogo)"
        LOCALIDAD = "localidad", "Localidad (catálogo, según la provincia elegida)"

    fuente_opciones = models.CharField(
        max_length=20,
        choices=FuenteOpciones.choices,
        null=True,
        blank=True,
        verbose_name="Opciones del catálogo",
        help_text="Si se indica, las opciones salen del catálogo geográfico y no se cargan a mano.",
    )
    depende_de = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dependientes",
        verbose_name="Depende de",
        help_text="Solo para Localidad: la pregunta de Provincia que la filtra.",
    )

    class Meta:
        verbose_name = "Pregunta global"
        verbose_name_plural = "Preguntas globales"
        ordering = ["orden", "id"]

    def __str__(self):
        return self.texto

    def save(self, *args, **kwargs):
        # RN-3 del Cambio 58: todo campo vive en un grupo. Sin uno explícito va
        # al Cuestionario social (si el seed ya lo creó).
        if self.grupo_id is None:
            self.grupo = GrupoRequisito.objects.filter(clave="cuestionario").first()
        super().save(*args, **kwargs)

    @property
    def es_pregunta(self):
        return self.origen == OrigenRequisito.PREGUNTA

    @property
    def vinculo_info(self):
        return {} if self.es_pregunta else VINCULOS_LEGAJO.get(self.vinculo, {})

    @property
    def es_identidad(self):
        """Los campos de identidad de la persona (no del apoderado): no se
        desactivan ni se hacen opcionales (D12)."""
        return self.origen == OrigenRequisito.LEGAJO and bool(self.vinculo_info.get("identidad"))

    @property
    def solo_lectura(self):
        return bool(self.vinculo_info.get("solo_lectura"))


class RequisitoNativo(TimeStamped):
    """Requisito configurable de un programa, segmento o subsegmento. Genera un
    campo obligatorio en el formulario del territorial (RN-32).

    Ancla en exactamente un nivel: ``programa`` (lo heredan todos sus
    segmentos), ``segmento`` (con ``subsegmento`` nulo) o ``subsegmento``.
    """

    texto = models.CharField(max_length=500, verbose_name="Texto")
    tipo = models.CharField(max_length=20, choices=TipoCampo.choices, verbose_name="Tipo de campo")
    opciones = models.JSONField(
        null=True,
        blank=True,
        verbose_name="Opciones",
        help_text="Lista de strings; solo para SELECTOR / SELECTOR_MULTIPLE.",
    )
    presentacion = models.CharField(
        max_length=20,
        choices=PresentacionCampo.choices,
        default=PresentacionCampo.LISTA,
        blank=True,
        verbose_name="Presentación",
        help_text="Solo para Selector / Selector múltiple: cómo elige la persona entre las opciones.",
    )
    canal = models.CharField(
        max_length=10,
        choices=CanalFormulario.choices,
        default=CanalFormulario.AMBOS,
        verbose_name="Se pide en",
    )
    programa = models.ForeignKey(
        ProgramaSiis,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="requisitos",
        verbose_name="Programa",
        help_text="Si se indica, el requisito es del programa y lo heredan todos sus segmentos.",
    )
    segmento = models.ForeignKey(
        Segmento,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="requisitos",
        verbose_name="Segmento",
    )
    subsegmento = models.ForeignKey(
        Subsegmento,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="requisitos",
        verbose_name="Subsegmento",
        help_text="Si es nulo, el requisito es del segmento; si no, del subsegmento.",
    )
    orden = models.PositiveIntegerField(default=0, verbose_name="Orden")
    obligatorio = models.BooleanField(default=True, verbose_name="Obligatorio")
    # Cambio 80: el alta de beneficiarios en SIIS (Cambio 73) tomaba domicilio,
    # estado civil y lugar de nacimiento solo de preguntas generales marcadas
    # con un destino. En el catálogo real esos datos son requisitos del
    # segmento, así que el marcador vive también acá, con la misma lista.
    destino_siis = models.CharField(
        max_length=20,
        choices=PreguntaGlobal.DestinoSiis.choices,
        blank=True,
        default="",
        db_index=True,
        verbose_name="Este dato alimenta a SIIS como",
        help_text=(
            "Con qué campo del alta de beneficiarios en SIIS se corresponde la respuesta. "
            "Un solo requisito por destino dentro del mismo programa, segmento o subsegmento."
        ),
    )

    class Meta:
        verbose_name = "Requisito nativo"
        verbose_name_plural = "Requisitos nativos"
        ordering = ["orden", "id"]

    def __str__(self):
        if self.subsegmento_id:
            destino = self.subsegmento.nombre
        elif self.segmento_id:
            destino = self.segmento.nombre
        else:
            destino = self.programa.nombre if self.programa_id else "—"
        return f"{destino}: {self.texto}"

    def clean(self):
        """Un solo ancla: programa, segmento o subsegmento (dentro de su segmento)."""
        super().clean()
        if self.programa_id and (self.segmento_id or self.subsegmento_id):
            raise ValidationError("Un requisito de programa no puede apuntar además a un segmento o subsegmento.")
        if not self.programa_id and not self.segmento_id:
            raise ValidationError("El requisito debe pertenecer a un programa o a un segmento.")
        if self.subsegmento_id and self.segmento_id:
            if self.subsegmento.segmento_id != self.segmento_id:
                raise ValidationError({"subsegmento": "El subsegmento debe pertenecer al segmento seleccionado."})

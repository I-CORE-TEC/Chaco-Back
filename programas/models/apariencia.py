"""Apariencia del link público de inscripción de Becas (análisis 011).

Colores, textos, logos y contacto que ve la persona en ``/portal/inscripcion/<token>/`` y en el comprobante. Va
en un módulo aparte para no inflar ``models/__init__.py``, como ``stock.py``. Quién gana cuando un relevamiento
no tiene apariencia propia lo decide ``selectors/apariencia.py``; las escrituras van por ``services/apariencia.py``.
"""

import uuid

from django.contrib.auth.models import User
from django.core.validators import RegexValidator
from django.db import models

from core.colores import es_color, validar_color, validar_contraste
from core.models import TimeStamped
from core.rutas_media import ruta_apariencia_becas
from core.validators import validar_imagen_marca

validar_whatsapp = RegexValidator(r"^\d{10,13}\Z", "Escribí el WhatsApp solo con números, de 10 a 13 dígitos.")


class AparienciaLinkPublico(TimeStamped):
    """Una apariencia reutilizable. ``programa`` es nulo solo en DATAÑACH, la del sistema (``es_sistema``).

    La única predeterminada por programa la garantiza el servicio, con el programa bloqueado: MySQL y MariaDB
    descartan en silencio un ``UniqueConstraint(condition=...)``.
    """

    class Estado(models.TextChoices):
        ACTIVA = "ACTIVA", "Activa"
        ARCHIVADA = "ARCHIVADA", "Archivada"

    programa = models.ForeignKey(
        "programas.ProgramaSiis",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="apariencias",
        verbose_name="Programa",
    )
    nombre = models.CharField(max_length=80, verbose_name="Nombre interno")
    es_sistema = models.BooleanField(default=False, editable=False, verbose_name="Es la del sistema")
    es_predeterminada = models.BooleanField(default=False, editable=False, verbose_name="Es la predeterminada")
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.ACTIVA, verbose_name="Estado")

    logo = models.FileField(
        upload_to=ruta_apariencia_becas, blank=True, validators=[validar_imagen_marca], verbose_name="Logo principal"
    )
    logo_secundario = models.FileField(
        upload_to=ruta_apariencia_becas, blank=True, validators=[validar_imagen_marca], verbose_name="Logo secundario"
    )
    imagen_fondo = models.FileField(
        upload_to=ruta_apariencia_becas,
        blank=True,
        validators=[validar_imagen_marca],
        verbose_name="Imagen de fondo del panel",
    )
    marca_nombre = models.CharField(max_length=40, blank=True, verbose_name="Nombre de marca")
    marca_bajada = models.CharField(max_length=80, blank=True, verbose_name="Bajada de marca")

    color_principal = models.CharField(
        max_length=7, validators=[validar_color, validar_contraste], verbose_name="Color principal"
    )
    # Sin contraste: el texto se apoya en el principal y el rosa de siempre (#f98dff) no lo cumple.
    color_secundario = models.CharField(
        max_length=7, blank=True, validators=[validar_color], verbose_name="Segundo color del degradé"
    )
    color_pie = models.CharField(
        max_length=7, validators=[validar_color, validar_contraste], verbose_name="Color del pie"
    )

    etiqueta = models.CharField(max_length=80, blank=True, verbose_name="Etiqueta")
    titulo = models.CharField(max_length=90, verbose_name="Título")
    bajada = models.CharField(max_length=200, blank=True, verbose_name="Bajada")
    texto_confirmacion = models.CharField(max_length=300, blank=True, verbose_name="Mensaje de inscripción enviada")
    texto_no_disponible = models.CharField(max_length=300, blank=True, verbose_name="Mensaje de link no disponible")

    contacto_email = models.EmailField(blank=True, verbose_name="Correo de consultas")
    contacto_whatsapp = models.CharField(
        max_length=13, blank=True, validators=[validar_whatsapp], verbose_name="WhatsApp"
    )
    contacto_aclaracion = models.CharField(max_length=80, blank=True, verbose_name="Aclaración")

    # Nombra los archivos públicos sin exponer el pk. En MySQL/MariaDB es ``char(36)``: se busca
    # con ``q_uuid_en_texto``.
    clave_publica = models.UUIDField(default=uuid.uuid4, unique=True, editable=False, verbose_name="Clave pública")
    modificado_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        editable=False,
        related_name="+",
        verbose_name="Modificó",
    )

    class Meta:
        verbose_name = "Apariencia del link público"
        verbose_name_plural = "Apariencias del link público"
        ordering = ["nombre", "id"]
        constraints = [
            models.UniqueConstraint(fields=["programa", "nombre"], name="apariencia_nombre_por_programa"),
        ]

    def __str__(self):
        return self.nombre

    @property
    def paleta(self):
        """Principal, segundo y pie, solo los que son un color: van dentro de un ``style``."""
        colores = (self.color_principal, self.color_secundario or self.color_principal, self.color_pie)
        return [color for color in colores if es_color(color)]

    @property
    def archivada(self):
        return self.estado == self.Estado.ARCHIVADA

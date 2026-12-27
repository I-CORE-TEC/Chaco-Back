"""Piezas que comparten los modelos de Becas: pausa, borrado lógico y rutas de archivo."""

from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone

from core.models import TimeStamped
from core.rutas_media import PREFIJO_ADJUNTO_BECAS as _PREFIJO_ADJUNTO_BECAS
from core.rutas_media import PREFIJO_PADRON_BECAS as _PREFIJO_PADRON_BECAS
from core.rutas_media import nombre_opaco


def ruta_adjunto_becas(instance, filename):
    """Nombre no adivinable para los adjuntos del formulario (seguridad, 26/08/2026).

    Django conservaba el nombre original, así que el primero que subía ``dni.jpg``
    quedaba en una ruta que se adivina con un diccionario de cien entradas. Con un
    UUID el nombre deja de ser enumerable; el archivo original no aporta nada, la
    trazabilidad la da el ``AdjuntoFormulario``.

    El prefijo sale de ``core.archivos`` porque es lo que ``media_protegida`` usa
    para saber de quién es el archivo (SEC-09 etapa 2).
    """
    return f"{_PREFIJO_ADJUNTO_BECAS}{timezone.now():%Y/%m}/{nombre_opaco(filename)}"


def ruta_padron_becas(instance, filename):
    """Ídem para el Excel del padrón, que es la lista de habilitados completa."""
    return f"{_PREFIJO_PADRON_BECAS}{nombre_opaco(filename)}"


class PausableMixin(models.Model):
    pausado = models.BooleanField(default=False, db_index=True, verbose_name="Pausado")
    pausa_motivo = models.TextField(blank=True, default="", verbose_name="Motivo de la pausa")
    pausado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Pausado por",
    )
    pausado_en = models.DateTimeField(null=True, blank=True, verbose_name="Fecha de pausa")

    class Meta:
        abstract = True

    @property
    def pausa_efectiva(self):
        return self if self.pausado else None


class NoEliminadosManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(eliminado_en__isnull=True)


class EliminableMixin(models.Model):
    """Borrado lógico de la estructura de Becas (programa, segmento, subsegmento,
    convocatoria y relevamiento).

    ``objects`` es el manager por defecto y **no** devuelve lo eliminado: así lo
    eliminado desaparece de todas las pantallas, de la API de campo, del portal y de
    los procesos sin tocar cada consulta, y los managers de relación inversos
    (``programa.segmentos``) heredan el mismo filtro. ``todos`` ve también lo
    eliminado; lo usan las validaciones de unicidad, porque la fila sigue en la base.

    Ojo: el filtro del manager **no** viaja en los joins (``Count("segmentos")``,
    ``filter(segmentos__…)``); ahí hay que filtrar ``eliminado_en`` a mano. El borrado
    en cascada y sus reglas viven en ``programas.services.eliminacion``.
    """

    eliminado_en = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name="Eliminado el")
    eliminado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Eliminado por",
    )

    objects = NoEliminadosManager()
    todos = models.Manager()

    class Meta:
        abstract = True

    @property
    def eliminado(self):
        return self.eliminado_en is not None


class RegistroPausa(TimeStamped):
    class Accion(models.TextChoices):
        PAUSAR = "PAUSAR", "Pausar"
        REANUDAR = "REANUDAR", "Reanudar"

    tipo_entidad = models.CharField(max_length=30, db_index=True, verbose_name="Tipo de elemento")
    objeto_id = models.PositiveBigIntegerField(db_index=True, verbose_name="ID del elemento")
    objeto_nombre = models.CharField(max_length=255, verbose_name="Elemento")
    accion = models.CharField(max_length=10, choices=Accion.choices, verbose_name="Acción")
    motivo = models.TextField(verbose_name="Motivo")
    usuario = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="registros_pausa",
        verbose_name="Usuario",
    )

    class Meta:
        ordering = ["-creado", "-pk"]
        verbose_name = "Registro de pausa"
        verbose_name_plural = "Registros de pausa"

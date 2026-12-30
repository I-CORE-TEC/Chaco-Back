"""La casa donde vive la gente del legajo.

Vivir en la misma casa y ser familia son cosas distintas: el parentesco está en ``VinculoFamiliar`` y la
residencia acá. Una persona vive en una sola vivienda (``Ciudadano.vivienda``), así nadie se cuenta dos veces.
"""

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from core.coordenadas import VALIDADORES_LATITUD, VALIDADORES_LONGITUD
from core.models import TimeStamped

from .base import Ciudadano


class Vivienda(TimeStamped):
    domicilio = models.CharField(max_length=240)
    localidad = models.ForeignKey(
        "core.Localidad", on_delete=models.SET_NULL, null=True, blank=True, related_name="viviendas"
    )
    latitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True, validators=VALIDADORES_LATITUD)
    longitud = models.DecimalField(
        max_digits=9, decimal_places=6, null=True, blank=True, validators=VALIDADORES_LONGITUD
    )
    tipo_vivienda = models.CharField(
        max_length=20, choices=Ciudadano.TipoVivienda.choices, blank=True, verbose_name="Tipo de vivienda"
    )
    tenencia_vivienda = models.CharField(
        max_length=20, choices=Ciudadano.TenenciaVivienda.choices, blank=True, verbose_name="Tenencia"
    )
    cuartos = models.PositiveSmallIntegerField(
        null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(30)], verbose_name="Cuartos"
    )

    class Meta:
        verbose_name = "Vivienda"
        verbose_name_plural = "Viviendas"

    def __str__(self):
        return self.domicilio

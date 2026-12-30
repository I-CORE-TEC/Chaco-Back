"""Vínculo familiar entre personas alojadas, para la app de campo.

La app nombra a la otra persona por **su estadía**, nunca por su id de legajo: así solo se puede vincular con alguien
alojado donde corresponde. El vínculo lo guarda el mismo servicio que usa el legajo de la web
(``legajos.services.familiares``), sin «viven en la misma casa»: compartir una pieza de la institución no lo prueba.
"""

from django.core.exceptions import ValidationError

from legajos.models import TipoVinculo
from legajos.services.familiares import vincular, ya_son_familiares
from legajos.services.grupos_familiares import NO_SON_FAMILIA
from programas.models import Estadia

#: Los que ofrece la app: los que cuentan como familia.
PARENTESCOS = [(valor, titulo) for valor, titulo in TipoVinculo.choices if valor not in NO_SON_FAMILIA]

MENSAJE_NO_ALOJADA = "Esa persona ya no está alojada acá."
MENSAJE_MISMA_PERSONA = "Es la misma persona."


def _familiar(alojados, familiar_estadia_id, persona):
    """La persona de esa estadía, si está entre ``alojados`` (un queryset de estadías) y no es ``persona``."""

    estadia = alojados.select_related("ciudadano").filter(pk=familiar_estadia_id).first()
    if estadia is None:
        raise ValidationError({"familiar_estadia_id": MENSAJE_NO_ALOJADA})
    if estadia.ciudadano_id == persona.pk:
        raise ValidationError({"familiar_estadia_id": MENSAJE_MISMA_PERSONA})
    return estadia.ciudadano


def vincular_al_ingresar(estadia, familiar_estadia_id, tipo_vinculo):
    """Quien ingresa (``estadia``) es ``tipo_vinculo`` de alguien de **su pieza**. Si ya eran familia, queda igual."""

    pieza_id = estadia.plaza.pieza_id if estadia.plaza_id else None
    alojados = Estadia.objects.activas().filter(plaza__pieza_id=pieza_id) if pieza_id else Estadia.objects.none()
    familiar = _familiar(alojados, familiar_estadia_id, estadia.ciudadano)
    if not ya_son_familiares(familiar, estadia.ciudadano):
        vincular(familiar, estadia.ciudadano, tipo_vinculo, False)


def vincular_alojados(estadia, familiar_estadia_id, tipo_vinculo):
    """La persona de ``estadia`` es ``tipo_vinculo`` de otra alojada en la misma institución y edificio."""

    alojados = Estadia.objects.activas().filter(
        dispositivo_id=estadia.dispositivo_id, plaza__sector__edificio_id=estadia.plaza.sector.edificio_id
    )
    familiar = _familiar(alojados, familiar_estadia_id, estadia.ciudadano)
    try:
        vincular(familiar, estadia.ciudadano, tipo_vinculo, False)
    except ValidationError as error:
        raise ValidationError({"familiar_estadia_id": error.messages}) from None

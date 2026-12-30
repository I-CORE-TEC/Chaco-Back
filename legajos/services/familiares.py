"""Alta y baja a mano de un familiar desde el legajo."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from core.dni import es_codigo_sin_documento, validar_documento_buscado
from legajos.models import Ciudadano, VinculoFamiliar


def buscar_por_documento(texto):
    """El legajo con ese DNI o ese código de persona sin documento, escrito como en el resto del sistema."""
    documento = validar_documento_buscado(texto)
    campo = "codigo_sin_documento" if es_codigo_sin_documento(documento) else "dni"
    return Ciudadano.objects.filter(**{campo: documento}).first()


def _entre(persona, otra):
    return VinculoFamiliar.objects.filter(
        Q(ciudadano_principal=persona, ciudadano_vinculado=otra)
        | Q(ciudadano_principal=otra, ciudadano_vinculado=persona)
    )


@transaction.atomic
def agregar_familiar(persona, documento, tipo_vinculo, convive):
    """``otra`` pasa a ser, para ``persona``, su ``tipo_vinculo``. Entre dos personas hay un solo vínculo activo."""
    otra = buscar_por_documento(documento)
    if otra is None:
        raise ValidationError("No hay un legajo con ese documento o código. Creá primero el legajo.")
    if otra.pk == persona.pk:
        raise ValidationError("Es el documento de la misma persona.")
    return vincular(persona, otra, tipo_vinculo, convive)


@transaction.atomic
def vincular(persona, otra, tipo_vinculo, convive):
    """Lo de :func:`agregar_familiar` con la otra persona ya identificada (la app la elige por su cama)."""
    if otra.pk == persona.pk:
        raise ValidationError("Es la misma persona.")
    # Con las dos personas tomadas en orden, dos altas a la vez no dejan dos vínculos.
    list(Ciudadano.objects.select_for_update().filter(pk__in=[persona.pk, otra.pk]).order_by("pk"))
    if _entre(persona, otra).filter(activo=True).exists():
        raise ValidationError(f"{otra.nombre_completo} ya figura como familiar.")
    VinculoFamiliar.objects.update_or_create(
        ciudadano_principal=persona,
        ciudadano_vinculado=otra,
        tipo_vinculo=tipo_vinculo,
        defaults={"activo": True, "convive": convive},
    )
    return otra


def ya_son_familiares(persona, otra):
    return _entre(persona, otra).filter(activo=True).exists()


def quitar_familiar(persona, otra):
    """Da de baja lo que las une. No borra: queda quién fue y desde cuándo."""
    for vinculo in _entre(persona, otra).filter(activo=True):
        vinculo.activo = False
        vinculo.save(update_fields=["activo", "modificado"])

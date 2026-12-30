"""Alta y baja a mano de un familiar desde el legajo."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from legajos.models import Ciudadano, VinculoFamiliar


def buscar_por_documento(texto):
    """El legajo con ese DNI (con o sin puntos) o con ese código de persona sin documento."""
    texto = (texto or "").strip()
    if not texto:
        return None
    dni = texto.replace(".", "").replace(" ", "")
    return Ciudadano.objects.filter(Q(dni=dni) | Q(codigo_sin_documento__iexact=texto)).first()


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


def quitar_familiar(persona, otra):
    """Da de baja lo que las une. No borra: queda quién fue y desde cuándo."""
    for vinculo in _entre(persona, otra).filter(activo=True):
        vinculo.activo = False
        vinculo.save(update_fields=["activo", "modificado"])

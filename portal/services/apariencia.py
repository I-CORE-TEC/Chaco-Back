"""La apariencia del link en las pantallas que no arma ``portal.views.inscripcion`` (análisis 011)."""

from django.urls import Resolver404, resolve

from programas.models import Relevamiento
from programas.selectors.apariencia import APARIENCIA_DATANACH, apariencia_efectiva
from programas.services.becas import relevamiento_publico_por_token


def apariencia_de_la_ruta(ruta):
    """La del link al que apunta ``ruta``, o DATAÑACH si no es la de un link.

    La usa «La página venció»: la persona venía de su link y tiene que reconocerlo.
    """
    try:
        token = resolve(ruta).kwargs.get("token")
    except Resolver404:
        token = None
    if token is None:
        return APARIENCIA_DATANACH
    relevamiento = (
        relevamiento_publico_por_token(
            token, Relevamiento.objects.select_related("convocatoria__segmento", "apariencia")
        )
        .order_by("pk")
        .first()
    )
    return apariencia_efectiva(relevamiento) if relevamiento else APARIENCIA_DATANACH

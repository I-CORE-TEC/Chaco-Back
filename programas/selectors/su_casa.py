"""Lo que el revisor de Becas ve de la casa del titular del caso (Cambio 716)."""

from django.core.exceptions import PermissionDenied

from core.edad import edad_en_anios
from core.rbac import puede
from legajos.services.viviendas import ocupacion
from programas.models import Formulario
from programas.services.autorizacion import assert_alcance_formulario
from programas.services.estadias import CAP_VER_CIUDADANO

#: Cuántos casos de convivientes se nombran en el aviso.
CASOS_EN_EL_AVISO = 5


def _en_alcance(user, formulario):
    try:
        assert_alcance_formulario(user, formulario)
    except PermissionDenied:
        return False
    return True


def su_casa(user, formulario):
    """``None`` sin ``ciudadano.ver``, sin titular o sin vivienda."""
    titular = formulario.ciudadano
    if titular is None or titular.vivienda_id is None or not puede(user, CAP_VER_CIUDADANO):
        return None
    casa = titular.vivienda
    habitantes = list(casa.habitantes.order_by("apellido", "nombre", "pk"))
    otros = [persona for persona in habitantes if persona.pk != titular.pk]
    casos = (
        Formulario.objects.filter(ciudadano__in=otros)
        .select_related("ciudadano", "relevamiento__convocatoria__segmento__programa")
        .order_by("-pk")[:CASOS_EN_EL_AVISO]
    )
    return {
        "casa": casa,
        "titular": titular,
        "total": len(habitantes),
        "ocupacion": ocupacion(len(habitantes), casa.cuartos),
        "personas": [{"persona": p, "edad": edad_en_anios(p.fecha_nacimiento)} for p in otros],
        "casos": [caso for caso in casos if _en_alcance(user, caso)],
    }
